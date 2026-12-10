"""REST endpoints for MCP OAuth consent and connection management."""

from __future__ import annotations

import secrets
from datetime import timedelta
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.deps import brand_in_workspace, get_current_user, get_membership
from app.mcp.oauth import BUFFER_MCP_ENDPOINT, MCP_SCOPES, _as_utc, revoke_connection
from app.models import (
    BrandProfile,
    ContentDraft,
    ContentIdea,
    ContentOpportunity,
    ConversationTheme,
    Integration,
    McpAuthorizationCode,
    McpAuthRequest,
    McpConnection,
    McpOAuthClient,
    Membership,
    ResearchSource,
    User,
    Workspace,
    utcnow,
)
from app.present import brand_out, idea_out, source_out
from app.security import hash_token
from app.textutil import clean_ready_to_post, trim_text

router = APIRouter(prefix="/mcp", tags=["mcp"])


class OAuthDecisionIn(BaseModel):
    request_id: str
    scopes: list[str] | None = None


def _append_query(url: str, params: dict[str, str]) -> str:
    parsed = urlparse(url)
    existing = dict(parse_qsl(parsed.query, keep_blank_values=True))
    existing.update({k: v for k, v in params.items() if v is not None})
    return urlunparse(parsed._replace(query=urlencode(existing)))


class PublicApiUrlIn(BaseModel):
    public_api_url: str


@router.post("/public-url")
def set_public_api_url(
    payload: PublicApiUrlIn,
    _membership: Membership = Depends(get_membership),
):
    from pathlib import Path

    url = payload.public_api_url.strip().rstrip("/")
    if not url.startswith("https://"):
        raise HTTPException(status_code=422, detail="Enter a valid public https:// URL (e.g. https://your-tunnel.trycloudflare.com).")
    if url.endswith("/mcp"):
        url = url[:-4].rstrip("/")

    settings.public_api_url = url
    env_path = Path(__file__).resolve().parents[3] / ".env"
    if env_path.exists():
        lines = env_path.read_text(encoding="utf-8").splitlines()
        updated = False
        out_lines = []
        for line in lines:
            if line.startswith("PUBLIC_API_URL="):
                out_lines.append(f"PUBLIC_API_URL={url}")
                updated = True
            else:
                out_lines.append(line)
        if not updated:
            out_lines.append(f"PUBLIC_API_URL={url}")
        env_path.write_text("\n".join(out_lines) + "\n", encoding="utf-8")

    return {
        "public_api_url": url,
        "mcp_endpoint": f"{url}/mcp",
        "oauth_authorization_server": f"{url}/.well-known/oauth-authorization-server",
        "note": "Saved to .env. Restart uvicorn if it was started before this URL was set so OAuth discovery metadata updates.",
    }


@router.get("/status")
def mcp_status(request: Request, membership: Membership = Depends(get_membership), db: Session = Depends(get_db)):
    buffer_integration = (
        db.query(Integration)
        .filter(Integration.workspace_id == membership.workspace_id, Integration.provider == "buffer")
        .one_or_none()
    )
    active_count = (
        db.query(McpConnection)
        .filter(McpConnection.workspace_id == membership.workspace_id, McpConnection.status == "active")
        .count()
    )
    base_api = settings.public_api_url.rstrip("/")
    fwd_host = request.headers.get("x-forwarded-host") or request.headers.get("host") or ""
    fwd_proto = request.headers.get("x-forwarded-proto") or request.url.scheme
    if base_api.startswith("http://localhost") and fwd_host and "localhost" not in fwd_host and "127.0.0.1" not in fwd_host:
        base_api = f"{fwd_proto}://{fwd_host}".rstrip("/")
    return {
        "mcp_endpoint": f"{base_api}/mcp",
        "oauth_authorization_server": f"{base_api}/.well-known/oauth-authorization-server",
        "buffer_mcp_endpoint": BUFFER_MCP_ENDPOINT,
        "buffer_api_connected": bool(buffer_integration and buffer_integration.status == "connected"),
        "active_connections_count": active_count,
        "supported_scopes": MCP_SCOPES,
    }


@router.get("/connections")
def list_connections(membership: Membership = Depends(get_membership), db: Session = Depends(get_db)):
    rows = (
        db.query(McpConnection)
        .filter(McpConnection.workspace_id == membership.workspace_id)
        .order_by(McpConnection.created_at.desc())
        .all()
    )
    workspace = db.get(Workspace, membership.workspace_id)
    user_ids = {row.user_id for row in rows}
    users = {
        u.id: u
        for u in db.query(User).filter(User.id.in_(user_ids)).all()
    } if user_ids else {}
    return {
        "connections": [
            {
                "id": row.id,
                "client_id": row.client_id,
                "client_name": row.client_name,
                "workspace_id": row.workspace_id,
                "workspace_name": workspace.name if workspace else "",
                "user_id": row.user_id,
                "user_name": users[row.user_id].name if row.user_id in users else "",
                "user_email": users[row.user_id].email if row.user_id in users else "",
                "scopes": list(row.scopes or []),
                "status": row.status,
                "created_at": row.created_at.isoformat() if row.created_at else None,
                "last_used_at": row.last_used_at.isoformat() if row.last_used_at else None,
                "revoked_at": row.revoked_at.isoformat() if row.revoked_at else None,
            }
            for row in rows
        ]
    }


@router.post("/connections/{connection_id}/revoke")
def revoke_mcp_connection(
    connection_id: str,
    membership: Membership = Depends(get_membership),
    db: Session = Depends(get_db),
):
    conn = revoke_connection(db, connection_id=connection_id, workspace_id=membership.workspace_id)
    if conn is None:
        raise HTTPException(status_code=404, detail="MCP connection not found.")
    return {"id": conn.id, "status": conn.status, "revoked_at": conn.revoked_at.isoformat() if conn.revoked_at else None}


@router.get("/oauth/request/{request_id}")
def get_oauth_request(
    request_id: str,
    membership: Membership = Depends(get_membership),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    req = db.get(McpAuthRequest, request_id)
    if req is None:
        raise HTTPException(status_code=404, detail="Authorization request not found or expired.")
    expires_at = _as_utc(req.expires_at)
    if expires_at is None or expires_at <= utcnow():
        db.delete(req)
        db.commit()
        raise HTTPException(status_code=410, detail="Authorization request has expired. Please restart from your AI client.")
    client = db.get(McpOAuthClient, req.client_id)
    workspace = db.get(Workspace, membership.workspace_id)
    return {
        "request_id": req.id,
        "client_id": req.client_id,
        "client_name": client.client_name if client else "MCP Client",
        "redirect_uri": req.redirect_uri,
        "scopes": list(req.scopes or MCP_SCOPES),
        "workspace_id": membership.workspace_id,
        "workspace_name": workspace.name if workspace else "",
        "user_email": user.email,
    }


@router.post("/oauth/approve")
def approve_oauth_request(
    payload: OAuthDecisionIn,
    membership: Membership = Depends(get_membership),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    req = db.get(McpAuthRequest, payload.request_id)
    if req is None:
        raise HTTPException(status_code=404, detail="Authorization request not found.")
    expires_at = _as_utc(req.expires_at)
    if expires_at is None or expires_at <= utcnow():
        db.delete(req)
        db.commit()
        raise HTTPException(status_code=410, detail="Authorization request has expired.")

    requested_scopes = list(req.scopes or MCP_SCOPES)
    granted_scopes = (
        [s for s in payload.scopes if s in requested_scopes]
        if payload.scopes
        else requested_scopes
    ) or requested_scopes

    raw_code = f"crc_{secrets.token_urlsafe(32)}"
    auth_code = McpAuthorizationCode(
        code_hash=hash_token(raw_code),
        client_id=req.client_id,
        user_id=user.id,
        workspace_id=membership.workspace_id,
        redirect_uri=req.redirect_uri,
        redirect_uri_provided_explicitly=req.redirect_uri_provided_explicitly,
        code_challenge=req.code_challenge,
        scopes=granted_scopes,
        resource=req.resource,
        expires_at=utcnow() + timedelta(minutes=10),
    )
    db.add(auth_code)
    db.delete(req)
    db.commit()

    params: dict[str, str] = {"code": raw_code}
    if req.state:
        params["state"] = req.state
    return {"redirect_to": _append_query(req.redirect_uri, params)}


@router.post("/oauth/deny")
def deny_oauth_request(
    payload: OAuthDecisionIn,
    _membership: Membership = Depends(get_membership),
    db: Session = Depends(get_db),
):
    req = db.get(McpAuthRequest, payload.request_id)
    if req is None:
        raise HTTPException(status_code=404, detail="Authorization request not found.")
    redirect_uri = req.redirect_uri
    state = req.state
    db.delete(req)
    db.commit()
    params: dict[str, str] = {"error": "access_denied", "error_description": "User denied access."}
    if state:
        params["state"] = state
    return {"redirect_to": _append_query(redirect_uri, params)}


class AssistantPromptIn(BaseModel):
    message: str
    brand_id: str | None = None


class AssistantSaveDraftIn(BaseModel):
    brand_id: str | None = None
    title: str
    platform: str = "linkedin"
    body: str
    source_ids: list[str] = []


@router.post("/assistant")
def workspace_assistant(
    payload: AssistantPromptIn,
    membership: Membership = Depends(get_membership),
    db: Session = Depends(get_db),
):
    import json
    from app.ai.llm import complete_json

    prompt = payload.message.strip()
    if not prompt:
        raise HTTPException(status_code=422, detail="Enter a question or request for the assistant.")

    brand: BrandProfile | None = None
    target_brand_id = payload.brand_id or membership.active_brand_id
    if target_brand_id:
        brand = brand_in_workspace(db, membership, target_brand_id)
    else:
        brand = (
            db.query(BrandProfile)
            .filter(BrandProfile.workspace_id == membership.workspace_id)
            .order_by(BrandProfile.created_at.asc())
            .first()
        )

    if brand is None:
        return {
            "answer": "You don't have a brand profile in this workspace yet. Create a brand on the Brand page (or open the Buffer Demo from Overview) and then ask again.",
            "sources": [],
            "draft": None,
            "brand_id": None,
            "note": None,
        }

    profile = brand_out(brand)
    opps = (
        db.query(ContentOpportunity)
        .filter(ContentOpportunity.workspace_id == membership.workspace_id, ContentOpportunity.brand_id == brand.id)
        .order_by(ContentOpportunity.research_date.desc())
        .limit(5)
        .all()
    )
    themes = (
        db.query(ConversationTheme)
        .filter(ConversationTheme.workspace_id == membership.workspace_id, ConversationTheme.brand_id == brand.id)
        .order_by(ConversationTheme.created_at.desc())
        .limit(5)
        .all()
    )
    sources = (
        db.query(ResearchSource)
        .filter(ResearchSource.workspace_id == membership.workspace_id, ResearchSource.brand_id == brand.id)
        .order_by(ResearchSource.retrieved_at.desc())
        .limit(8)
        .all()
    )
    source_map = {s.id: s for s in sources}

    system = (
        "You are Content Radar's built-in workspace assistant. Answer the user's request clearly in plain English "
        "using ONLY the provided brand profile, audience themes, opportunities, and verified sources. "
        "Never invent facts, URLs, or performance metrics. "
        "Return JSON with keys: answer (string), source_ids (list of matching source id strings), "
        "and optional draft (object with title, platform, body, or null if no post draft was requested)."
    )
    user_ctx = json.dumps(
        {
            "user_request": prompt,
            "brand": {
                "name": profile.get("name"),
                "industry": profile.get("industry"),
                "business_description": profile.get("business_description"),
                "target_audience": profile.get("target_audience"),
                "tones": profile.get("tones"),
                "writing_style": profile.get("writing_style"),
                "words_to_use": profile.get("words_to_use"),
                "words_to_avoid": profile.get("words_to_avoid"),
            },
            "themes": [
                {
                    "title": t.title,
                    "recurrence": t.recurrence,
                    "coverage_status": t.coverage_status,
                    "coverage_explanation": t.coverage_explanation,
                }
                for t in themes
            ],
            "opportunities": [
                {
                    "topic": o.topic,
                    "why_it_matters": o.why_it_matters,
                    "coverage_status": o.coverage_status,
                    "missing_angle": o.missing_angle,
                }
                for o in opps
            ],
            "sources": [
                {
                    "id": s.id,
                    "title": s.title,
                    "url": s.url,
                    "excerpt": trim_text(s.excerpt, 300),
                }
                for s in sources
            ],
        }
    )

    res = complete_json(system, user_ctx, "workspace assistant")
    if res.data and str(res.data.get("answer") or "").strip():
        used_ids = [sid for sid in (res.data.get("source_ids") or []) if sid in source_map]
        if not used_ids:
            used_ids = [s.id for s in sources[:3]]
        raw_draft = res.data.get("draft")
        draft_out = None
        if isinstance(raw_draft, dict) and str(raw_draft.get("body") or "").strip():
            draft_out = {
                "title": trim_text(str(raw_draft.get("title") or "AI Draft"), 140),
                "platform": str(raw_draft.get("platform") or (profile.get("platforms") or ["linkedin"])[0]),
                "body": clean_ready_to_post(str(raw_draft.get("body"))),
                "source_ids": used_ids,
            }
        return {
            "answer": str(res.data["answer"]).strip(),
            "sources": [source_out(source_map[sid]) for sid in used_ids],
            "draft": draft_out,
            "brand_id": brand.id,
            "note": res.note,
        }

    # Deterministic fallback when LLM is unavailable
    lines = [f"Brand: {brand.name} ({brand.industry})."]
    if opps:
        lines.append("Top Missing Conversations found in your workspace:")
        for idx, opp in enumerate(opps[:3], start=1):
            lines.append(f"{idx}. {opp.topic} — Coverage: {opp.coverage_status.replace('_', ' ')}.")
    else:
        lines.append("No researched opportunities are saved yet. Run research on the Research page to uncover audience conversations.")
    return {
        "answer": "\n".join(lines),
        "sources": [source_out(s) for s in sources[:3]],
        "draft": None,
        "brand_id": brand.id,
        "note": res.note,
    }


@router.post("/assistant/save-draft")
def save_assistant_draft(
    payload: AssistantSaveDraftIn,
    membership: Membership = Depends(get_membership),
    db: Session = Depends(get_db),
):
    target_brand_id = payload.brand_id or membership.active_brand_id
    if target_brand_id:
        brand = brand_in_workspace(db, membership, target_brand_id)
    else:
        brand = (
            db.query(BrandProfile)
            .filter(BrandProfile.workspace_id == membership.workspace_id)
            .order_by(BrandProfile.created_at.asc())
            .first()
        )
    if brand is None:
        raise HTTPException(status_code=404, detail="No brand profile found.")

    valid_sources = (
        db.query(ResearchSource)
        .filter(
            ResearchSource.workspace_id == membership.workspace_id,
            ResearchSource.brand_id == brand.id,
            ResearchSource.id.in_(payload.source_ids),
        )
        .all()
        if payload.source_ids
        else []
    )
    cleaned_body = clean_ready_to_post(payload.body)
    idea = ContentIdea(
        workspace_id=membership.workspace_id,
        brand_id=brand.id,
        status="draft",
        title=trim_text(payload.title, 140) or "Assistant Draft",
        platform=payload.platform or "linkedin",
        format="linkedin_post" if payload.platform == "linkedin" else "educational",
        body=cleaned_body,
        rich_content={
            "html": "".join(f"<p>{p}</p>" for p in cleaned_body.split("\n\n") if p.strip()),
        },
        source_ids=[s.id for s in valid_sources],
        generation_meta={"origin": "builtin_assistant"},
    )
    db.add(idea)
    db.flush()
    db.add(ContentDraft(idea_id=idea.id, body=cleaned_body, snapshot={"title": idea.title, "body": cleaned_body}, reason="assistant"))
    db.commit()
    db.refresh(idea)
    return {"idea": idea_out(idea, valid_sources)}


class ToolExecuteIn(BaseModel):
    arguments: dict = {}


@router.get("/tools")
def list_native_mcp_tools(_membership: Membership = Depends(get_membership)):
    from app.mcp.executor import discover_native_tools

    tools = discover_native_tools()
    return {"tools": tools, "count": len(tools)}


@router.post("/tools/{tool_name}/execute")
async def execute_native_mcp_tool(
    tool_name: str,
    payload: ToolExecuteIn,
    membership: Membership = Depends(get_membership),
    db: Session = Depends(get_db),
):
    from app.mcp.executor import execute_native_tool

    try:
        return await execute_native_tool(
            db,
            workspace_id=membership.workspace_id,
            user_id=membership.user_id,
            tool_name=tool_name,
            arguments=payload.arguments,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/executions")
def list_tool_executions(membership: Membership = Depends(get_membership), db: Session = Depends(get_db)):
    from app.models import McpToolExecution
    from app.present import iso

    rows = (
        db.query(McpToolExecution)
        .filter(McpToolExecution.workspace_id == membership.workspace_id)
        .order_by(McpToolExecution.created_at.desc())
        .limit(40)
        .all()
    )
    return {
        "executions": [
            {
                "id": r.id,
                "tool_name": r.tool_name,
                "provider": r.provider,
                "status": r.status,
                "result_summary": r.result_summary,
                "error": r.error,
                "duration_ms": r.duration_ms,
                "created_at": iso(r.created_at),
            }
            for r in rows
        ]
    }
