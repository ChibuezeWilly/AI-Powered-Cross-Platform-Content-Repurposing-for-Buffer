"""BYOK AI Provider Connections & Contextual Research Chat API."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.ai.providers import PROVIDER_CATALOG, AIProviderError, validate_and_list_models
from app.database import get_db
from app.deps import get_membership
from app.models import AIConversation, AIMessage, AIProviderConnection, Membership, utcnow
from app.present import iso
from app.security import decrypt_json, encrypt_json
from app.services.ai_chat import run_chat_turn, stream_chat_turn_sse

router = APIRouter(prefix="/ai", tags=["ai"])


class ProviderCreateIn(BaseModel):
    provider: str
    api_key: str = Field(min_length=8, max_length=2000)
    selected_model: str = ""
    label: str = ""
    is_default: bool = True


class ProviderPatchIn(BaseModel):
    selected_model: str | None = None
    label: str | None = None
    is_default: bool | None = None
    api_key: str | None = None


class ConversationCreateIn(BaseModel):
    brand_id: str | None = None
    title: str = "New research chat"
    context_type: str = "general"
    context_id: str | None = None
    provider_connection_id: str | None = None
    model: str = ""


class ConversationPatchIn(BaseModel):
    title: str | None = None
    provider_connection_id: str | None = None
    model: str | None = None


class ChatMessageIn(BaseModel):
    content: str = Field(min_length=1, max_length=12000)
    stream: bool = False


def _provider_out(conn: AIProviderConnection) -> dict:
    # NEVER expose secret_blob or raw API keys
    return {
        "id": conn.id,
        "provider": conn.provider,
        "label": conn.label or PROVIDER_CATALOG.get(conn.provider, {}).get("name", conn.provider),
        "selected_model": conn.selected_model,
        "is_default": conn.is_default,
        "status": conn.status,
        "has_key": bool(conn.secret_blob),
        "last_tested_at": iso(conn.last_tested_at),
        "last_error": conn.last_error,
        "created_at": iso(conn.created_at),
    }


def _conv_out(conv: AIConversation) -> dict:
    return {
        "id": conv.id,
        "brand_id": conv.brand_id,
        "title": conv.title,
        "context_type": conv.context_type,
        "context_id": conv.context_id,
        "provider_connection_id": conv.provider_connection_id,
        "model": conv.model,
        "created_at": iso(conv.created_at),
        "updated_at": iso(conv.updated_at),
    }


def _msg_out(msg: AIMessage) -> dict:
    return {
        "id": msg.id,
        "role": msg.role,
        "content": msg.content,
        "citations": list(msg.citations or []),
        "tool_calls": list(msg.tool_calls or []),
        "provider": msg.provider,
        "model": msg.model,
        "usage": msg.usage or {},
        "created_at": iso(msg.created_at),
    }


@router.get("/providers")
def list_providers(membership: Membership = Depends(get_membership), db: Session = Depends(get_db)):
    rows = (
        db.query(AIProviderConnection)
        .filter(
            AIProviderConnection.workspace_id == membership.workspace_id,
            AIProviderConnection.user_id == membership.user_id,
            AIProviderConnection.status != "revoked",
        )
        .order_by(AIProviderConnection.is_default.desc(), AIProviderConnection.created_at.desc())
        .all()
    )
    return {
        "connections": [_provider_out(r) for r in rows],
        "catalog": list(PROVIDER_CATALOG.values()),
    }


@router.post("/providers")
def create_provider_connection(
    payload: ProviderCreateIn,
    membership: Membership = Depends(get_membership),
    db: Session = Depends(get_db),
):
    provider = payload.provider.strip().lower()
    try:
        models = validate_and_list_models(provider, payload.api_key)
    except AIProviderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    if payload.is_default:
        db.query(AIProviderConnection).filter(
            AIProviderConnection.workspace_id == membership.workspace_id,
            AIProviderConnection.user_id == membership.user_id,
        ).update({AIProviderConnection.is_default: False}, synchronize_session=False)

    chosen_model = payload.selected_model.strip() or (models[0] if models else "")
    conn = AIProviderConnection(
        workspace_id=membership.workspace_id,
        user_id=membership.user_id,
        provider=provider,
        label=payload.label.strip() or PROVIDER_CATALOG[provider]["name"],
        secret_blob=encrypt_json({"api_key": payload.api_key.strip()}),
        selected_model=chosen_model,
        is_default=payload.is_default,
        status="active",
        last_tested_at=utcnow(),
    )
    db.add(conn)
    db.commit()
    db.refresh(conn)
    return {"connection": _provider_out(conn), "models": models}


@router.post("/providers/{conn_id}/test")
def test_provider_connection(
    conn_id: str,
    membership: Membership = Depends(get_membership),
    db: Session = Depends(get_db),
):
    conn = _require_conn(db, membership, conn_id)
    api_key = str(decrypt_json(conn.secret_blob).get("api_key") or "")
    try:
        models = validate_and_list_models(conn.provider, api_key)
        conn.status = "active"
        conn.last_error = None
        conn.last_tested_at = utcnow()
        db.commit()
        return {"ok": True, "connection": _provider_out(conn), "models": models}
    except AIProviderError as exc:
        conn.status = "invalid"
        conn.last_error = str(exc)
        conn.last_tested_at = utcnow()
        db.commit()
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/providers/{conn_id}/models")
def list_provider_models(
    conn_id: str,
    membership: Membership = Depends(get_membership),
    db: Session = Depends(get_db),
):
    conn = _require_conn(db, membership, conn_id)
    api_key = str(decrypt_json(conn.secret_blob).get("api_key") or "")
    try:
        models = validate_and_list_models(conn.provider, api_key)
        return {"models": models}
    except AIProviderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.patch("/providers/{conn_id}")
def update_provider_connection(
    conn_id: str,
    payload: ProviderPatchIn,
    membership: Membership = Depends(get_membership),
    db: Session = Depends(get_db),
):
    conn = _require_conn(db, membership, conn_id)
    if payload.api_key:
        try:
            validate_and_list_models(conn.provider, payload.api_key)
        except AIProviderError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
        conn.secret_blob = encrypt_json({"api_key": payload.api_key.strip()})
        conn.status = "active"
        conn.last_error = None
        conn.last_tested_at = utcnow()
    if payload.selected_model is not None:
        conn.selected_model = payload.selected_model.strip()
    if payload.label is not None:
        conn.label = payload.label.strip()
    if payload.is_default:
        db.query(AIProviderConnection).filter(
            AIProviderConnection.workspace_id == membership.workspace_id,
            AIProviderConnection.user_id == membership.user_id,
        ).update({AIProviderConnection.is_default: False}, synchronize_session=False)
        conn.is_default = True
    db.commit()
    db.refresh(conn)
    return {"connection": _provider_out(conn)}


@router.delete("/providers/{conn_id}")
def delete_provider_connection(
    conn_id: str,
    membership: Membership = Depends(get_membership),
    db: Session = Depends(get_db),
):
    conn = _require_conn(db, membership, conn_id)
    conn.status = "revoked"
    conn.secret_blob = ""
    conn.is_default = False
    db.commit()
    return {"revoked": True}


@router.get("/conversations")
def list_conversations(membership: Membership = Depends(get_membership), db: Session = Depends(get_db)):
    rows = (
        db.query(AIConversation)
        .filter(
            AIConversation.workspace_id == membership.workspace_id,
            AIConversation.user_id == membership.user_id,
        )
        .order_by(AIConversation.updated_at.desc())
        .limit(50)
        .all()
    )
    return {"conversations": [_conv_out(r) for r in rows]}


@router.post("/conversations")
def create_conversation(
    payload: ConversationCreateIn,
    membership: Membership = Depends(get_membership),
    db: Session = Depends(get_db),
):
    conv = AIConversation(
        workspace_id=membership.workspace_id,
        user_id=membership.user_id,
        brand_id=payload.brand_id or membership.active_brand_id,
        title=payload.title.strip() or "New research chat",
        context_type=payload.context_type.strip() or "general",
        context_id=payload.context_id,
        provider_connection_id=payload.provider_connection_id,
        model=payload.model.strip(),
    )
    db.add(conv)
    db.commit()
    db.refresh(conv)
    return {"conversation": _conv_out(conv)}


@router.get("/conversations/{conv_id}")
def get_conversation(
    conv_id: str,
    membership: Membership = Depends(get_membership),
    db: Session = Depends(get_db),
):
    conv = _require_conv(db, membership, conv_id)
    msgs = (
        db.query(AIMessage)
        .filter(AIMessage.conversation_id == conv.id)
        .order_by(AIMessage.created_at.asc())
        .all()
    )
    return {"conversation": _conv_out(conv), "messages": [_msg_out(m) for m in msgs]}


@router.patch("/conversations/{conv_id}")
def patch_conversation(
    conv_id: str,
    payload: ConversationPatchIn,
    membership: Membership = Depends(get_membership),
    db: Session = Depends(get_db),
):
    conv = _require_conv(db, membership, conv_id)
    if payload.title is not None:
        conv.title = payload.title.strip()[:300] or conv.title
    if payload.provider_connection_id is not None:
        conv.provider_connection_id = payload.provider_connection_id
    if payload.model is not None:
        conv.model = payload.model.strip()
    db.commit()
    db.refresh(conv)
    return {"conversation": _conv_out(conv)}


@router.delete("/conversations/{conv_id}")
def delete_conversation(
    conv_id: str,
    membership: Membership = Depends(get_membership),
    db: Session = Depends(get_db),
):
    conv = _require_conv(db, membership, conv_id)
    db.delete(conv)
    db.commit()
    return {"deleted": True}


@router.post("/conversations/{conv_id}/messages")
def send_chat_message(
    conv_id: str,
    payload: ChatMessageIn,
    membership: Membership = Depends(get_membership),
    db: Session = Depends(get_db),
):
    conv = _require_conv(db, membership, conv_id)
    if payload.stream:
        return StreamingResponse(
            stream_chat_turn_sse(db, conversation=conv, user_content=payload.content),
            media_type="text/event-stream",
        )
    try:
        user_msg, assistant_msg = run_chat_turn(db, conversation=conv, user_content=payload.content)
        return {
            "conversation": _conv_out(conv),
            "user_message": _msg_out(user_msg),
            "assistant_message": _msg_out(assistant_msg),
        }
    except AIProviderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


def _require_conn(db: Session, membership: Membership, conn_id: str) -> AIProviderConnection:
    conn = db.get(AIProviderConnection, conn_id)
    if (
        conn is None
        or conn.workspace_id != membership.workspace_id
        or conn.user_id != membership.user_id
        or conn.status == "revoked"
    ):
        raise HTTPException(status_code=404, detail="AI provider connection not found.")
    return conn


def _require_conv(db: Session, membership: Membership, conv_id: str) -> AIConversation:
    conv = db.get(AIConversation, conv_id)
    if conv is None or conv.workspace_id != membership.workspace_id or conv.user_id != membership.user_id:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return conv
