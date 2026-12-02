from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.buffer.client import BufferAuthError, BufferError, BufferRateLimitError
from app.config import settings
from app.database import get_db
from app.deps import brand_in_workspace, get_current_user, get_membership
from app.models import BufferChannel, BufferOrganization, ContentIdea, Integration, Membership, User
from app.present import channel_out, gap_out, integration_out, organization_out, sync_out
from app.schemas import ApiKeyIn, BufferSend, ChannelAssign
from app.services.buffer_sync import (
    SyncConflict,
    SyncExpired,
    begin_oauth,
    connect_saved,
    delete_api_key,
    disconnect_integration,
    finish_oauth,
    oauth_enabled,
    save_api_key,
    send_idea,
    sync_account,
    update_api_key,
)
from app.services.gaps import find_gaps

router = APIRouter(prefix="/buffer", tags=["buffer"])


@router.get("/status")
def status(membership: Membership = Depends(get_membership), db: Session = Depends(get_db)):
    integration = (
        db.query(Integration)
        .filter(Integration.workspace_id == membership.workspace_id, Integration.provider == "buffer")
        .one_or_none()
    )
    orgs = db.query(BufferOrganization).filter(BufferOrganization.workspace_id == membership.workspace_id).all()
    channels = db.query(BufferChannel).filter(BufferChannel.workspace_id == membership.workspace_id).all()
    return {
        **integration_out(integration),
        "oauth_enabled": oauth_enabled(),
        "organizations": [organization_out(org) for org in orgs],
        "channels": [channel_out(channel) for channel in channels],
    }


@router.post("/oauth/start")
def oauth_start(
    membership: Membership = Depends(get_membership),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        url = begin_oauth(db, membership.workspace_id, user.id)
    except BufferError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"url": url}


@router.get("/oauth/callback")
def oauth_callback(code: str = "", state: str = "", db: Session = Depends(get_db)):
    target = settings.public_app_url.rstrip("/") + "/buffer"
    if not code or not state:
        return RedirectResponse(f"{target}?error=missing_code")
    try:
        finish_oauth(db, code, state)
    except (BufferError, SyncExpired) as exc:
        return RedirectResponse(f"{target}?error={quote(str(exc))}")
    return RedirectResponse(f"{target}?connected=1")


@router.post("/api-key")
def api_key(payload: ApiKeyIn, membership: Membership = Depends(get_membership), db: Session = Depends(get_db)):
    integration = save_api_key(db, membership.workspace_id, payload.api_key.strip())
    return integration_out(integration)


@router.patch("/api-key")
def edit_api_key(payload: ApiKeyIn, membership: Membership = Depends(get_membership), db: Session = Depends(get_db)):
    integration = update_api_key(db, membership.workspace_id, payload.api_key.strip())
    if integration is None:
        raise HTTPException(status_code=404, detail="No API key is saved.")
    return integration_out(integration)


@router.delete("/api-key")
def remove_api_key(membership: Membership = Depends(get_membership), db: Session = Depends(get_db)):
    delete_api_key(db, membership.workspace_id)
    return integration_out(None)


@router.post("/connect")
def connect(membership: Membership = Depends(get_membership), db: Session = Depends(get_db)):
    try:
        connect_saved(db, membership.workspace_id)
    except (BufferAuthError, SyncExpired) as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except BufferRateLimitError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except BufferError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return status(membership, db)


@router.post("/disconnect")
def disconnect_post(membership: Membership = Depends(get_membership), db: Session = Depends(get_db)):
    disconnect_integration(db, membership.workspace_id)
    return status(membership, db)


@router.post("/sync")
def sync(membership: Membership = Depends(get_membership), db: Session = Depends(get_db)):
    try:
        sync_account(db, membership.workspace_id)
    except SyncExpired as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except BufferRateLimitError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except BufferError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return status(membership, db)


@router.patch("/channels/{channel_id}")
def assign_channel(
    channel_id: str,
    payload: ChannelAssign,
    membership: Membership = Depends(get_membership),
    db: Session = Depends(get_db),
):
    channel = db.get(BufferChannel, channel_id)
    if channel is None or channel.workspace_id != membership.workspace_id:
        raise HTTPException(status_code=404, detail="Channel not found.")
    if payload.brand_id:
        brand_in_workspace(db, membership, payload.brand_id)
    channel.brand_id = payload.brand_id
    db.commit()
    db.refresh(channel)
    return channel_out(channel)


@router.delete("")
def disconnect(membership: Membership = Depends(get_membership), db: Session = Depends(get_db)):
    disconnect_integration(db, membership.workspace_id)
    return {"connected": False}


@router.post("/ideas/{idea_id}/send")
def send(
    idea_id: str,
    payload: BufferSend,
    membership: Membership = Depends(get_membership),
    db: Session = Depends(get_db),
):
    idea = db.get(ContentIdea, idea_id)
    if idea is None or idea.workspace_id != membership.workspace_id:
        raise HTTPException(status_code=404, detail="Idea not found.")
    if idea.status not in {"approved", "sent_to_buffer"}:
        raise HTTPException(status_code=409, detail="Approve the idea before sending it to Buffer.")
    channel = None
    organization_buffer_id = None
    if payload.channel_id:
        channel = db.get(BufferChannel, payload.channel_id)
        if channel is None or channel.workspace_id != membership.workspace_id:
            raise HTTPException(status_code=404, detail="Channel not found.")
    if payload.organization_id:
        org = db.get(BufferOrganization, payload.organization_id)
        if org is None or org.workspace_id != membership.workspace_id:
            raise HTTPException(status_code=404, detail="Buffer organization not found.")
        organization_buffer_id = org.buffer_id
    elif channel is not None and channel.organization_id:
        org = db.get(BufferOrganization, channel.organization_id)
        organization_buffer_id = org.buffer_id if org else None
    try:
        record = send_idea(
            db,
            workspace_id=membership.workspace_id,
            idea=idea,
            action=payload.action,
            organization_buffer_id=organization_buffer_id,
            channel=channel,
            confirm_schedule=payload.confirm_schedule,
            due_at=payload.due_at,
        )
    except SyncConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except SyncExpired as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except BufferRateLimitError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except BufferError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    db.refresh(idea)
    return {"sync": sync_out(record), "idea": {"id": idea.id, "status": idea.status}}


@router.get("/gaps")
def gaps(brand_id: str, membership: Membership = Depends(get_membership), db: Session = Depends(get_db)):
    brand_in_workspace(db, membership, brand_id)
    try:
        result = find_gaps(db, membership.workspace_id, brand_id)
    except SyncExpired as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except BufferError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    recommendations = []
    for row in result["recommendations"]:
        idea_title = None
        topic = None
        if row.idea_id:
            idea = db.get(ContentIdea, row.idea_id)
            idea_title = idea.title if idea else None
        if row.opportunity_id:
            from app.models import ContentOpportunity

            opportunity = db.get(ContentOpportunity, row.opportunity_id)
            topic = opportunity.topic if opportunity else None
        recommendations.append(gap_out(row, idea_title, topic))
    return {
        "recommendations": recommendations,
        "note": result.get("note"),
        "posts_without_time": result.get("posts_without_time", 0),
        "timezone": result.get("timezone"),
    }
