"""Native Integrations, Buffer Publishing, and Analytics API endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.buffer.client import BufferAuthError, BufferError, BufferRateLimitError
from app.database import get_db
from app.deps import get_membership
from app.integrations.buffer_mcp import buffer_adapter
from app.models import Membership, PublishingJob
from app.present import iso

router = APIRouter(prefix="/integrations", tags=["integrations"])


class BufferConnectIn(BaseModel):
    api_key: str = Field(min_length=8, max_length=2000)


class SchedulePostIn(BaseModel):
    idea_id: str
    channel_id: str
    action: str = "draft"
    due_at: str | None = None
    confirm_publish: bool = False


@router.get("")
def list_integrations(membership: Membership = Depends(get_membership), db: Session = Depends(get_db)):
    buf = buffer_adapter.get_status(db, membership.workspace_id)
    return {
        "integrations": [
            {
                "id": "buffer",
                "name": "Buffer",
                "category": "publishing",
                "logo": "/buffer-logo.png",
                "description": (
                    "Connect your Buffer account to sync channels, save approved drafts, schedule posts, "
                    "and inspect publishing history directly inside Content Radar."
                ),
                "permissions_explanation": (
                    "Your Buffer API key grants Content Radar server-side access to read your Buffer organizations, "
                    "channels, and posts, and to create drafts or scheduled posts only when you explicitly confirm. "
                    "Keys are encrypted at rest and never exposed to the browser."
                ),
                "connected": bool(buf.get("connected")),
                "status": buf.get("status", "disconnected"),
                "mcp_endpoint": buf.get("mcp_endpoint"),
                "mcp_tools": buf.get("mcp_tools", []),
                "mcp_tool_count": buf.get("mcp_tool_count", 0),
                "last_synced_at": buf.get("last_synced_at"),
                "organizations": buf.get("organizations", []),
                "channels": buf.get("channels", []),
            }
        ]
    }


@router.post("/buffer/connect")
def connect_buffer(
    payload: BufferConnectIn,
    membership: Membership = Depends(get_membership),
    db: Session = Depends(get_db),
):
    try:
        return buffer_adapter.connect_with_api_key(
            db,
            workspace_id=membership.workspace_id,
            api_key=payload.api_key,
            discover_mcp=True,
        )
    except BufferAuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except BufferRateLimitError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except BufferError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/buffer/disconnect")
def disconnect_buffer(membership: Membership = Depends(get_membership), db: Session = Depends(get_db)):
    return buffer_adapter.disconnect(db, membership.workspace_id)


@router.get("/buffer/publishing")
def publishing_overview(membership: Membership = Depends(get_membership), db: Session = Depends(get_db)):
    status = buffer_adapter.get_status(db, membership.workspace_id)
    jobs = (
        db.query(PublishingJob)
        .filter(PublishingJob.workspace_id == membership.workspace_id)
        .order_by(PublishingJob.created_at.desc())
        .limit(40)
        .all()
    )
    posts: list[dict] = []
    posts_error: str | None = None
    if status.get("connected"):
        try:
            posts = buffer_adapter.list_posts(db, membership.workspace_id, statuses=["scheduled", "draft", "sent"], limit=40)
        except BufferError as exc:
            posts_error = str(exc)

    return {
        "connected": bool(status.get("connected")),
        "channels": status.get("channels", []),
        "posts": posts,
        "posts_error": posts_error,
        "jobs": [
            {
                "id": j.id,
                "provider": j.provider,
                "idea_id": j.idea_id,
                "channel_id": j.channel_id,
                "action": j.action,
                "status": j.status,
                "provider_post_id": j.provider_post_id,
                "scheduled_at": iso(j.scheduled_at),
                "error": j.error,
                "created_at": iso(j.created_at),
            }
            for j in jobs
        ],
    }


@router.post("/buffer/schedule")
def schedule_buffer_post(
    payload: SchedulePostIn,
    membership: Membership = Depends(get_membership),
    db: Session = Depends(get_db),
):
    try:
        return buffer_adapter.send_post(
            db,
            workspace_id=membership.workspace_id,
            user_id=membership.user_id,
            idea_id=payload.idea_id,
            channel_id=payload.channel_id,
            action=payload.action,
            due_at=payload.due_at,
            confirm_publish=payload.confirm_publish,
        )
    except BufferAuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except BufferError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/buffer/cancel/{provider_post_id}")
def cancel_buffer_post(
    provider_post_id: str,
    membership: Membership = Depends(get_membership),
    db: Session = Depends(get_db),
):
    try:
        return buffer_adapter.cancel_post(db, membership.workspace_id, provider_post_id)
    except BufferAuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except BufferError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/buffer/analytics")
def buffer_analytics(membership: Membership = Depends(get_membership), db: Session = Depends(get_db)):
    status = buffer_adapter.get_status(db, membership.workspace_id)
    if not status.get("connected"):
        return {
            "connected": False,
            "posts": [],
            "by_platform": {},
            "metrics_available": False,
            "note": "Connect Buffer on the Integrations page to view publishing analytics.",
        }
    try:
        posts = buffer_adapter.list_posts(db, membership.workspace_id, statuses=["sent"], limit=40)
    except BufferError as exc:
        return {
            "connected": True,
            "posts": [],
            "by_platform": {},
            "metrics_available": False,
            "note": str(exc),
        }

    by_platform: dict[str, int] = {}
    for p in posts:
        plat = p.get("platform") or "unknown"
        by_platform[plat] = by_platform.get(plat, 0) + 1

    return {
        "connected": True,
        "posts": posts,
        "by_platform": by_platform,
        "metrics_available": False,
        "note": (
            "Buffer GraphQL returned post history and channel distribution. Engagement counters (likes, shares, "
            "impressions) are not exposed by this Buffer API tier and are shown as unavailable rather than 0."
        ),
    }
