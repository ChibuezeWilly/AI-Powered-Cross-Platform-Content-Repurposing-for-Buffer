"""Contextual research chat, controlled tool execution, and citation extraction."""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from typing import Any

from sqlalchemy.orm import Session

from app.ai.providers import AIProviderError, chat_complete, stream_chat
from app.models import (
    AIConversation,
    AIMessage,
    AIProviderConnection,
    AIToolExecution,
    AudienceSignal,
    BrandProfile,
    ContentDraft,
    ContentIdea,
    ContentOpportunity,
    ConversationTheme,
    Membership,
    ResearchFinding,
    ResearchRun,
    ResearchSource,
    utcnow,
)
from app.present import brand_out, idea_out, opportunity_out, source_out
from app.security import decrypt_json
from app.services.content import generate_ideas
from app.textutil import clean_ready_to_post, tokenize, trim_text

CHAT_TOOLS: list[dict[str, Any]] = [
    {
        "name": "get_brand_profile",
        "description": "Retrieve the workspace brand profile, target audience, problems, topics, and brand voice.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "search_research",
        "description": "Search stored opportunities, findings, and sources in this workspace by keyword.",
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string", "description": "Keywords to search for"}},
            "required": ["query"],
        },
    },
    {
        "name": "get_opportunity_details",
        "description": "Retrieve full details and supporting source evidence for a specific opportunity ID.",
        "parameters": {
            "type": "object",
            "properties": {"opportunity_id": {"type": "string"}},
            "required": ["opportunity_id"],
        },
    },
    {
        "name": "get_audience_insights",
        "description": "Retrieve researched audience questions, pain points, and signals.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "get_trending_topics",
        "description": "Retrieve recurring/emerging conversation themes and trends.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "create_content_draft",
        "description": "Create a saved draft in Content Radar ONLY when the user explicitly asked to create a draft.",
        "parameters": {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "platform": {"type": "string"},
                "body": {"type": "string"},
                "opportunity_id": {"type": "string"},
            },
            "required": ["title", "body"],
        },
    },
]


def _resolve_brand(db: Session, workspace_id: str, user_id: str, brand_id: str | None) -> BrandProfile | None:
    if brand_id:
        b = db.get(BrandProfile, brand_id)
        if b is not None and b.workspace_id == workspace_id:
            return b
    m = db.query(Membership).filter(Membership.workspace_id == workspace_id, Membership.user_id == user_id).one_or_none()
    if m and m.active_brand_id:
        b = db.get(BrandProfile, m.active_brand_id)
        if b is not None and b.workspace_id == workspace_id:
            return b
    return (
        db.query(BrandProfile)
        .filter(BrandProfile.workspace_id == workspace_id)
        .order_by(BrandProfile.created_at.asc())
        .first()
    )


def build_chat_context(
    db: Session,
    *,
    conversation: AIConversation,
    user_query: str,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    brand = _resolve_brand(db, conversation.workspace_id, conversation.user_id, conversation.brand_id)
    if brand is None:
        return {"brand": None, "note": "No brand profile exists in this workspace yet."}, []

    profile = brand_out(brand)
    citations_map: dict[str, dict[str, Any]] = {}

    def _add_source(src: ResearchSource) -> dict[str, Any]:
        s = source_out(src)
        citations_map[src.id] = s
        return s

    attached_context: dict[str, Any] = {}
    if conversation.context_type == "opportunity" and conversation.context_id:
        opp = db.get(ContentOpportunity, conversation.context_id)
        if opp is not None and opp.workspace_id == conversation.workspace_id:
            attached_context["focused_opportunity"] = {
                "id": opp.id,
                "topic": opp.topic,
                "why_it_matters": opp.why_it_matters,
                "audience_reason": opp.audience_reason,
                "coverage_status": getattr(opp, "coverage_status", "insufficient_evidence"),
                "coverage_explanation": getattr(opp, "coverage_explanation", ""),
                "missing_angle": getattr(opp, "missing_angle", ""),
                "angles": list(opp.angles or []),
                "matched_brand_content": list(getattr(opp, "matched_brand_content", None) or []),
                "sources": [_add_source(s) for s in opp.sources],
            }
    elif conversation.context_type == "finding" and conversation.context_id:
        f = db.get(ResearchFinding, conversation.context_id)
        if f is not None and f.workspace_id == conversation.workspace_id:
            srcs = (
                db.query(ResearchSource)
                .filter(ResearchSource.id.in_(f.source_ids or []), ResearchSource.workspace_id == conversation.workspace_id)
                .all()
                if f.source_ids
                else []
            )
            attached_context["focused_finding"] = {
                "id": f.id,
                "finding_type": f.finding_type,
                "title": f.title,
                "description": f.description,
                "excerpts": list(f.excerpts or []),
                "sources": [_add_source(s) for s in srcs],
            }
    elif conversation.context_type == "source" and conversation.context_id:
        s = db.get(ResearchSource, conversation.context_id)
        if s is not None and s.workspace_id == conversation.workspace_id:
            attached_context["focused_source"] = _add_source(s)
    elif conversation.context_type == "run" and conversation.context_id:
        r = db.get(ResearchRun, conversation.context_id)
        if r is not None and r.workspace_id == conversation.workspace_id:
            attached_context["focused_run"] = {"id": r.id, "status": r.status, "stage": r.stage}

    # Keyword-based contextual retrieval (avoid sending entire DB)
    q_tokens = tokenize(user_query)
    opps = (
        db.query(ContentOpportunity)
        .filter(ContentOpportunity.workspace_id == conversation.workspace_id, ContentOpportunity.brand_id == brand.id)
        .order_by(ContentOpportunity.research_date.desc())
        .limit(20)
        .all()
    )
    scored_opps = []
    for o in opps:
        text_tokens = tokenize(f"{o.topic} {o.why_it_matters} {o.explanation}")
        overlap = len(q_tokens & text_tokens) if q_tokens else 1
        scored_opps.append((overlap, o))
    scored_opps.sort(key=lambda pair: pair[0], reverse=True)

    top_opps = []
    for _, o in scored_opps[:4]:
        for s in o.sources:
            _add_source(s)
        top_opps.append(
            {
                "id": o.id,
                "topic": o.topic,
                "why_it_matters": o.why_it_matters,
                "coverage_status": getattr(o, "coverage_status", "insufficient_evidence"),
                "source_ids": [s.id for s in o.sources],
            }
        )

    findings = (
        db.query(ResearchFinding)
        .filter(ResearchFinding.workspace_id == conversation.workspace_id, ResearchFinding.brand_id == brand.id)
        .order_by(ResearchFinding.created_at.desc())
        .limit(8)
        .all()
    )
    signals = (
        db.query(AudienceSignal)
        .filter(AudienceSignal.workspace_id == conversation.workspace_id, AudienceSignal.brand_id == brand.id)
        .order_by(AudienceSignal.created_at.desc())
        .limit(8)
        .all()
    )
    drafts = (
        db.query(ContentIdea)
        .filter(ContentIdea.workspace_id == conversation.workspace_id, ContentIdea.brand_id == brand.id)
        .order_by(ContentIdea.updated_at.desc())
        .limit(5)
        .all()
    )

    context_payload = {
        "brand": {
            "id": brand.id,
            "name": profile.get("name"),
            "industry": profile.get("industry"),
            "business_description": profile.get("business_description"),
            "target_audience": profile.get("target_audience"),
            "problems": profile.get("problems"),
            "topics": profile.get("topics"),
            "topics_to_avoid": profile.get("topics_to_avoid"),
            "tones": profile.get("tones"),
            "writing_style": profile.get("writing_style"),
        },
        **attached_context,
        "relevant_opportunities": top_opps,
        "recent_findings": [
            {"id": f.id, "type": f.finding_type, "title": f.title, "description": f.description}
            for f in findings[:5]
        ],
        "recent_audience_signals": [
            {"type": s.signal_type, "summary": s.summary, "source_url": s.source_url}
            for s in signals[:5]
        ],
        "recent_drafts": [{"id": d.id, "title": d.title, "platform": d.platform, "status": d.status} for d in drafts],
    }
    return context_payload, list(citations_map.values())


def execute_chat_tool(
    db: Session,
    *,
    conversation: AIConversation,
    tool_name: str,
    arguments: dict[str, Any],
) -> dict[str, Any]:
    started = time.perf_counter()
    status = "succeeded"
    error_msg: str | None = None
    result: dict[str, Any] = {}
    brand = _resolve_brand(db, conversation.workspace_id, conversation.user_id, conversation.brand_id)

    try:
        if tool_name == "get_brand_profile":
            if brand is None:
                result = {"error": "No brand profile found."}
            else:
                result = {"brand": brand_out(brand)}
        elif tool_name == "search_research":
            q = str(arguments.get("query") or "").strip().lower()
            opps = (
                db.query(ContentOpportunity)
                .filter(ContentOpportunity.workspace_id == conversation.workspace_id)
                .order_by(ContentOpportunity.research_date.desc())
                .limit(20)
                .all()
            )
            matched = [
                opportunity_out(o)
                for o in opps
                if not q or q in f"{o.topic} {o.explanation} {o.why_it_matters}".lower()
            ][:5]
            result = {"opportunities": matched}
        elif tool_name == "get_opportunity_details":
            opp_id = str(arguments.get("opportunity_id") or "")
            opp = db.get(ContentOpportunity, opp_id)
            if opp is None or opp.workspace_id != conversation.workspace_id:
                result = {"error": "Opportunity not found in this workspace."}
            else:
                result = {"opportunity": opportunity_out(opp)}
        elif tool_name == "get_audience_insights":
            signals = (
                db.query(AudienceSignal)
                .filter(AudienceSignal.workspace_id == conversation.workspace_id)
                .order_by(AudienceSignal.created_at.desc())
                .limit(12)
                .all()
            )
            result = {
                "signals": [
                    {"type": s.signal_type, "summary": s.summary, "source_url": s.source_url, "excerpt": s.source_excerpt}
                    for s in signals
                ]
            }
        elif tool_name == "get_trending_topics":
            themes = (
                db.query(ConversationTheme)
                .filter(ConversationTheme.workspace_id == conversation.workspace_id)
                .order_by(ConversationTheme.created_at.desc())
                .limit(10)
                .all()
            )
            result = {
                "trends": [
                    {"title": t.title, "recurrence": t.recurrence, "coverage_status": t.coverage_status}
                    for t in themes
                ]
            }
        elif tool_name == "create_content_draft":
            if brand is None:
                result = {"error": "No brand profile found."}
            else:
                title = trim_text(str(arguments.get("title") or "AI Research Draft"), 140)
                body = clean_ready_to_post(str(arguments.get("body") or ""))
                platform = str(arguments.get("platform") or "linkedin")
                opp_id = arguments.get("opportunity_id")
                opp = db.get(ContentOpportunity, str(opp_id)) if opp_id else None
                if opp is not None and opp.workspace_id != conversation.workspace_id:
                    opp = None
                idea = ContentIdea(
                    workspace_id=conversation.workspace_id,
                    brand_id=brand.id,
                    opportunity_id=opp.id if opp else None,
                    status="draft",
                    title=title,
                    platform=platform,
                    format="linkedin_post" if platform == "linkedin" else "educational",
                    body=body,
                    rich_content={"html": "".join(f"<p>{p}</p>" for p in body.split("\n\n") if p.strip())},
                    source_ids=[s.id for s in (opp.sources if opp else [])],
                    generation_meta={"origin": "byok_chat_tool", "conversation_id": conversation.id},
                )
                db.add(idea)
                db.flush()
                db.add(ContentDraft(idea_id=idea.id, body=body, snapshot={"title": title, "body": body}, reason="ai_chat"))
                db.commit()
                db.refresh(idea)
                result = {"created_draft": idea_out(idea, list(opp.sources) if opp else [])}
        else:
            status = "failed"
            error_msg = f"Unknown or disallowed tool: {tool_name}"
            result = {"error": error_msg}
    except Exception as exc:  # noqa: BLE001
        status = "failed"
        error_msg = str(exc)
        result = {"error": error_msg}
    finally:
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        db.add(
            AIToolExecution(
                conversation_id=conversation.id,
                workspace_id=conversation.workspace_id,
                user_id=conversation.user_id,
                tool_name=tool_name,
                arguments_json=arguments,
                status=status,
                result_summary=json.dumps(result, default=str)[:500],
                error=error_msg,
                duration_ms=elapsed_ms,
            )
        )
        db.commit()
    return result


def _system_prompt(context_payload: dict[str, Any]) -> str:
    return (
        "You are Content Radar's research and strategy assistant, operating with the user's connected AI model.\n"
        "Strict evidence rules:\n"
        "1. Distinguish clearly between: (a) What the retrieved sources explicitly say, (b) What Content Radar inferred, "
        "(c) Your strategic suggestions, and (d) General background knowledge.\n"
        "2. Cite supporting sources with clickable markdown links `[Source Title](url)` using ONLY URLs present in the context or tool outputs. "
        "Never fabricate URLs, publication dates, excerpts, or statistics.\n"
        "3. If evidence is limited or missing, state that limitation honestly.\n"
        "4. Only call `create_content_draft` when the user explicitly asks to create/save a draft.\n\n"
        f"Workspace Context JSON:\n{json.dumps(context_payload, default=str)[:14000]}"
    )


def _get_provider_creds(
    db: Session,
    *,
    workspace_id: str,
    user_id: str,
    connection_id: str | None,
) -> tuple[AIProviderConnection, str]:
    conn: AIProviderConnection | None = None
    if connection_id:
        c = db.get(AIProviderConnection, connection_id)
        if c is not None and c.workspace_id == workspace_id and c.user_id == user_id and c.status != "revoked":
            conn = c
    if conn is None:
        conn = (
            db.query(AIProviderConnection)
            .filter(
                AIProviderConnection.workspace_id == workspace_id,
                AIProviderConnection.user_id == user_id,
                AIProviderConnection.status != "revoked",
            )
            .order_by(AIProviderConnection.is_default.desc(), AIProviderConnection.created_at.desc())
            .first()
        )
    if conn is None:
        raise AIProviderError("No AI provider key is connected yet. Add your OpenAI or Anthropic key in AI Settings.", 400)
    secret = decrypt_json(conn.secret_blob)
    api_key = str(secret.get("api_key") or "").strip()
    if not api_key:
        raise AIProviderError("Stored API key is empty or revoked. Reconnect your AI provider.", 401)
    return conn, api_key


def run_chat_turn(
    db: Session,
    *,
    conversation: AIConversation,
    user_content: str,
) -> tuple[AIMessage, AIMessage]:
    conn, api_key = _get_provider_creds(
        db,
        workspace_id=conversation.workspace_id,
        user_id=conversation.user_id,
        connection_id=conversation.provider_connection_id,
    )
    model = conversation.model or conn.selected_model

    user_msg = AIMessage(conversation_id=conversation.id, role="user", content=user_content)
    db.add(user_msg)
    if conversation.title == "New research chat":
        conversation.title = trim_text(user_content, 80)
    conversation.updated_at = utcnow()
    db.commit()
    db.refresh(user_msg)

    history = (
        db.query(AIMessage)
        .filter(AIMessage.conversation_id == conversation.id)
        .order_by(AIMessage.created_at.asc())
        .all()
    )
    chat_msgs = [{"role": m.role, "content": m.content} for m in history[-12:] if m.role in {"user", "assistant"}]
    context_payload, citations = build_chat_context(db, conversation=conversation, user_query=user_content)
    sys_prompt = _system_prompt(context_payload)

    executed_tools: list[dict[str, Any]] = []
    resp = chat_complete(
        provider=conn.provider,
        api_key=api_key,
        model=model,
        system_prompt=sys_prompt,
        messages=chat_msgs,
        tools=CHAT_TOOLS,
    )

    if resp.get("tool_calls"):
        tool_results_summary = []
        for tc in resp["tool_calls"][:3]:
            out = execute_chat_tool(db, conversation=conversation, tool_name=tc["name"], arguments=tc.get("arguments") or {})
            executed_tools.append({"name": tc["name"], "arguments": tc.get("arguments") or {}, "result": out})
            tool_results_summary.append({"tool": tc["name"], "output": out})

        followup_msgs = [
            *chat_msgs,
            {
                "role": "assistant",
                "content": f"Tool results retrieved:\n{json.dumps(tool_results_summary, default=str)[:8000]}",
            },
            {
                "role": "user",
                "content": "Using those verified tool outputs and sources, answer my question clearly with clickable citations.",
            },
        ]
        resp = chat_complete(
            provider=conn.provider,
            api_key=api_key,
            model=model,
            system_prompt=sys_prompt,
            messages=followup_msgs,
            tools=None,
        )

    assistant_msg = AIMessage(
        conversation_id=conversation.id,
        role="assistant",
        content=resp.get("text") or "No response returned by the provider.",
        citations=citations,
        tool_calls=executed_tools,
        provider=conn.provider,
        model=model,
        usage=resp.get("usage") or {},
    )
    db.add(assistant_msg)
    conversation.updated_at = utcnow()
    db.commit()
    db.refresh(assistant_msg)
    return user_msg, assistant_msg


def stream_chat_turn_sse(
    db: Session,
    *,
    conversation: AIConversation,
    user_content: str,
) -> Iterator[str]:
    conn, api_key = _get_provider_creds(
        db,
        workspace_id=conversation.workspace_id,
        user_id=conversation.user_id,
        connection_id=conversation.provider_connection_id,
    )
    model = conversation.model or conn.selected_model

    user_msg = AIMessage(conversation_id=conversation.id, role="user", content=user_content)
    db.add(user_msg)
    if conversation.title == "New research chat":
        conversation.title = trim_text(user_content, 80)
    conversation.updated_at = utcnow()
    db.commit()
    db.refresh(user_msg)

    history = (
        db.query(AIMessage)
        .filter(AIMessage.conversation_id == conversation.id)
        .order_by(AIMessage.created_at.asc())
        .all()
    )
    chat_msgs = [{"role": m.role, "content": m.content} for m in history[-12:] if m.role in {"user", "assistant"}]
    context_payload, citations = build_chat_context(db, conversation=conversation, user_query=user_content)
    sys_prompt = _system_prompt(context_payload)

    yield f"event: meta\ndata: {json.dumps({'citations': citations, 'provider': conn.provider, 'model': model})}\n\n"
    full_text: list[str] = []
    try:
        for chunk in stream_chat(
            provider=conn.provider,
            api_key=api_key,
            model=model,
            system_prompt=sys_prompt,
            messages=chat_msgs,
        ):
            full_text.append(chunk)
            yield f"event: token\ndata: {json.dumps({'text': chunk})}\n\n"
    except AIProviderError as exc:
        yield f"event: error\ndata: {json.dumps({'detail': str(exc)})}\n\n"
        return

    assistant_msg = AIMessage(
        conversation_id=conversation.id,
        role="assistant",
        content="".join(full_text) or "No response returned.",
        citations=citations,
        tool_calls=[],
        provider=conn.provider,
        model=model,
        usage={},
    )
    db.add(assistant_msg)
    conversation.updated_at = utcnow()
    db.commit()
    db.refresh(assistant_msg)
    yield f"event: done\ndata: {json.dumps({'message_id': assistant_msg.id, 'citations': citations})}\n\n"
