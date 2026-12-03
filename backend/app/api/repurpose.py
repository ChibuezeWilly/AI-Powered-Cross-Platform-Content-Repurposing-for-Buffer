from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.buffer.client import BufferError, BufferRateLimitError
from app.database import get_db
from app.deps import get_current_user, get_membership
from app.models import Membership, RepurposedVariant, RepurposeSession, User
from app.present import repurpose_session_out, repurposed_variant_out, voice_profile_out
from app.schemas import (
    RepurposePlatformsIn,
    RepurposeSessionCreate,
    RepurposeSubmitIn,
    VariantApproveIn,
    VariantEditIn,
    VariantRegenerateIn,
    VoiceProfilePatch,
    VoiceProfileRebuildIn,
)
from app.services.buffer_sync import SyncExpired
from app.services.repurpose import (
    bulk_approve_variants,
    create_repurpose_session,
    edit_variant,
    fetch_buffer_posts,
    generate_variants_for_session,
    get_or_build_voice_profile,
    rebuild_voice_profile,
    regenerate_single_variant,
    set_variant_approval,
    submit_variants_to_buffer,
    update_voice_profile,
)

router = APIRouter(prefix="/repurpose", tags=["repurpose"])


def _require_session(db: Session, session_id: str, membership: Membership, user: User) -> RepurposeSession:
    session = db.get(RepurposeSession, session_id)
    if session is None or session.workspace_id != membership.workspace_id or session.user_id != user.id:
        raise HTTPException(status_code=404, detail="Repurpose session not found.")
    return session


def _require_variant(db: Session, session: RepurposeSession, variant_id: str) -> RepurposedVariant:
    variant = db.get(RepurposedVariant, variant_id)
    if variant is None or variant.session_id != session.id:
        raise HTTPException(status_code=404, detail="Repurposed variant not found.")
    return variant


@router.get("/buffer-posts")
def list_buffer_posts(
    status: str = Query(default="sent,scheduled,draft"),
    channel_id: str | None = Query(default=None),
    platform: str | None = Query(default=None),
    search: str = Query(default=""),
    limit: int = Query(default=50, ge=1, le=100),
    membership: Membership = Depends(get_membership),
    db: Session = Depends(get_db),
):
    statuses = [s.strip() for s in status.split(",") if s.strip()]
    try:
        posts = fetch_buffer_posts(
            db,
            membership.workspace_id,
            statuses=statuses,
            channel_id=channel_id,
            platform=platform,
            search=search,
            limit=limit,
        )
    except SyncExpired as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except BufferRateLimitError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except BufferError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"posts": posts}


@router.get("/voice-profile")
def get_voice_profile(
    membership: Membership = Depends(get_membership),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    profile = get_or_build_voice_profile(db, membership.workspace_id, user.id)
    return voice_profile_out(profile)


@router.post("/voice-profile/rebuild")
def rebuild_profile(
    payload: VoiceProfileRebuildIn,
    membership: Membership = Depends(get_membership),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    profile = rebuild_voice_profile(
        db,
        membership.workspace_id,
        user.id,
        samples=payload.samples,
        use_buffer_history=payload.use_buffer_history,
    )
    return voice_profile_out(profile)


@router.patch("/voice-profile")
def patch_profile(
    payload: VoiceProfilePatch,
    membership: Membership = Depends(get_membership),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    profile = get_or_build_voice_profile(db, membership.workspace_id, user.id)
    updated = update_voice_profile(db, profile, payload.model_dump(exclude_unset=True))
    return voice_profile_out(updated)


@router.get("/sessions")
def list_sessions(
    membership: Membership = Depends(get_membership),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(RepurposeSession)
        .filter(RepurposeSession.workspace_id == membership.workspace_id, RepurposeSession.user_id == user.id)
        .order_by(RepurposeSession.created_at.desc())
        .limit(30)
        .all()
    )
    return {"sessions": [repurpose_session_out(row) for row in rows]}


@router.post("/sessions")
def create_session(
    payload: RepurposeSessionCreate,
    membership: Membership = Depends(get_membership),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        session = create_repurpose_session(
            db,
            workspace_id=membership.workspace_id,
            user_id=user.id,
            payload=payload.model_dump(),
        )
    except BufferError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return repurpose_session_out(session)


@router.get("/sessions/{session_id}")
def get_session(
    session_id: str,
    membership: Membership = Depends(get_membership),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    session = _require_session(db, session_id, membership, user)
    return repurpose_session_out(session)


@router.delete("/sessions/{session_id}")
def delete_session(
    session_id: str,
    membership: Membership = Depends(get_membership),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    session = _require_session(db, session_id, membership, user)
    db.query(RepurposedVariant).filter(RepurposedVariant.session_id == session.id).delete(synchronize_session=False)
    db.delete(session)
    db.commit()
    return {"deleted": True}


@router.post("/sessions/{session_id}/generate")
def generate(
    session_id: str,
    payload: RepurposePlatformsIn | None = None,
    membership: Membership = Depends(get_membership),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    session = _require_session(db, session_id, membership, user)
    try:
        updated = generate_variants_for_session(
            db,
            session,
            platforms=payload.selected_platforms if payload else None,
        )
    except BufferError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return repurpose_session_out(updated)


@router.patch("/sessions/{session_id}/variants/{variant_id}")
def patch_variant(
    session_id: str,
    variant_id: str,
    payload: VariantEditIn,
    membership: Membership = Depends(get_membership),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    session = _require_session(db, session_id, membership, user)
    variant = _require_variant(db, session, variant_id)
    updated = edit_variant(
        db,
        session,
        variant,
        content=payload.content,
        thread_posts=payload.thread_posts,
        channel_id=payload.channel_id,
    )
    return repurposed_variant_out(updated)


@router.delete("/sessions/{session_id}/variants/{variant_id}")
def delete_variant(
    session_id: str,
    variant_id: str,
    membership: Membership = Depends(get_membership),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    session = _require_session(db, session_id, membership, user)
    variant = _require_variant(db, session, variant_id)
    db.delete(variant)
    db.flush()
    remaining = db.query(RepurposedVariant).filter(RepurposedVariant.session_id == session.id).all()
    if not remaining:
        session.status = "analyzed"
    elif any(item.approval_status == "approved" for item in remaining):
        session.status = "approved"
    else:
        session.status = "in_review"
    db.commit()
    db.refresh(session)
    return repurpose_session_out(session)


@router.post("/sessions/{session_id}/variants/{variant_id}/regenerate")
def regenerate_variant(
    session_id: str,
    variant_id: str,
    payload: VariantRegenerateIn,
    membership: Membership = Depends(get_membership),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    session = _require_session(db, session_id, membership, user)
    variant = _require_variant(db, session, variant_id)
    updated = regenerate_single_variant(
        db,
        session,
        variant,
        tone_override=payload.tone_override,
        approach=payload.approach,
    )
    return repurposed_variant_out(updated)


@router.post("/sessions/{session_id}/variants/{variant_id}/approve")
def approve_variant(
    session_id: str,
    variant_id: str,
    payload: VariantApproveIn,
    membership: Membership = Depends(get_membership),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    session = _require_session(db, session_id, membership, user)
    variant = _require_variant(db, session, variant_id)
    updated = set_variant_approval(db, session, variant, user.id, payload.approved)
    return repurposed_variant_out(updated)


@router.post("/sessions/{session_id}/approve-all")
def approve_all(
    session_id: str,
    membership: Membership = Depends(get_membership),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    session = _require_session(db, session_id, membership, user)
    updated = bulk_approve_variants(db, session, user.id)
    return repurpose_session_out(updated)


@router.post("/sessions/{session_id}/submit")
def submit(
    session_id: str,
    payload: RepurposeSubmitIn,
    membership: Membership = Depends(get_membership),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    session = _require_session(db, session_id, membership, user)
    try:
        updated = submit_variants_to_buffer(
            db,
            session,
            variant_ids=payload.variant_ids,
            action=payload.action,
            confirm_schedule=payload.confirm_schedule,
            due_at=payload.due_at,
            channel_overrides=payload.channel_overrides,
        )
    except SyncExpired as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except BufferRateLimitError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except BufferError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return repurpose_session_out(updated)
