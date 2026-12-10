"""Extended Content Radar MCP tools covering Research, Content, Management, Publishing, Analytics, and Integrations."""

from __future__ import annotations

import json
import re
from datetime import timedelta
from typing import Any

from mcp.server.mcpserver import MCPServer

from app.ai.llm import complete_json
from app.buffer.client import BufferError
from app.database import SessionLocal
from app.integrations.buffer_mcp import buffer_adapter
from app.models import (
    BrandProfile,
    ContentApproval,
    ContentDraft,
    ContentIdea,
    ContentOpportunity,
    Integration,
    PublishingJob,
    ResearchSource,
    utcnow,
)
from app.present import idea_out, opportunity_out, source_out
from app.services.content import generate_ideas, load_context, regenerate_section, snapshot_edit
from app.services.repurpose import (
    _generate_one_variant,
    analyze_source_post,
    evaluate_variant,
    get_or_build_voice_profile,
    normalize_buffer_service,
)
from app.textutil import clean_ready_to_post, trim_text


def register_extended_tools(server: MCPServer, require_auth, get_membership_and_brand) -> None:
    """Register research, content, management, publishing, analytics, and integration tools."""

    # --- Research ---
    @server.tool(
        name="discover_topics",
        description="READ-ONLY. Discover relevant topics based on the brand profile, industry, audience, and keywords.",
    )
    def discover_topics(query: str = "", brand_id: str | None = None, limit: int = 10) -> dict[str, Any]:
        _, workspace_id, _ = require_auth("research:read")
        user_id, workspace_id, _ = require_auth("research:read")
        db = SessionLocal()
        try:
            _, brand = get_membership_and_brand(db, user_id=user_id, workspace_id=workspace_id, brand_id=brand_id)
            ctx = load_context(db, brand.id)
            opps = (
                db.query(ContentOpportunity)
                .filter(ContentOpportunity.workspace_id == workspace_id, ContentOpportunity.brand_id == brand.id)
                .order_by(ContentOpportunity.research_date.desc())
                .limit(min(25, max(1, limit)))
                .all()
            )
            q_lower = query.strip().lower()
            topics = []
            for o in opps:
                if q_lower and q_lower not in f"{o.topic} {o.explanation}".lower():
                    continue
                topics.append(
                    {
                        "opportunity_id": o.id,
                        "topic": o.topic,
                        "coverage_status": getattr(o, "coverage_status", "insufficient_evidence"),
                        "platforms": list(o.platforms or []),
                    }
                )
            return {
                "brand_id": brand.id,
                "configured_topics": ctx.get("topics", []),
                "discovered_topics": topics,
            }
        finally:
            db.close()

    @server.tool(
        name="find_conversations",
        description="READ-ONLY. Find relevant audience discussions, questions, complaints, and opinions from stored research.",
    )
    def find_conversations(
        signal_type: str = "",
        query: str = "",
        brand_id: str | None = None,
        limit: int = 15,
    ) -> dict[str, Any]:
        from app.models import AudienceSignal

        user_id, workspace_id, _ = require_auth("research:read")
        db = SessionLocal()
        try:
            _, brand = get_membership_and_brand(db, user_id=user_id, workspace_id=workspace_id, brand_id=brand_id)
            q = db.query(AudienceSignal).filter(
                AudienceSignal.workspace_id == workspace_id, AudienceSignal.brand_id == brand.id
            )
            if signal_type.strip():
                q = q.filter(AudienceSignal.signal_type == signal_type.strip().lower())
            rows = q.order_by(AudienceSignal.created_at.desc()).limit(60).all()
            q_lower = query.strip().lower()
            matched = [
                {
                    "id": s.id,
                    "signal_type": s.signal_type,
                    "summary": s.summary,
                    "source_title": s.source_title,
                    "source_url": s.source_url,
                    "source_excerpt": s.source_excerpt,
                }
                for s in rows
                if not q_lower or q_lower in f"{s.summary} {s.source_excerpt}".lower()
            ][: min(25, max(1, limit))]
            return {"brand_id": brand.id, "conversations": matched}
        finally:
            db.close()

    @server.tool(
        name="get_source_links",
        description="READ-ONLY. Retrieve original source URLs and supporting references for a brand or opportunity.",
    )
    def get_source_links(opportunity_id: str | None = None, brand_id: str | None = None, limit: int = 20) -> dict[str, Any]:
        user_id, workspace_id, _ = require_auth("research:read")
        db = SessionLocal()
        try:
            _, brand = get_membership_and_brand(db, user_id=user_id, workspace_id=workspace_id, brand_id=brand_id)
            if opportunity_id:
                opp = db.get(ContentOpportunity, opportunity_id)
                if opp is None or opp.workspace_id != workspace_id:
                    raise ValueError("Opportunity not found in this workspace.")
                return {"sources": [source_out(s) for s in opp.sources]}
            rows = (
                db.query(ResearchSource)
                .filter(ResearchSource.workspace_id == workspace_id, ResearchSource.brand_id == brand.id)
                .order_by(ResearchSource.retrieved_at.desc())
                .limit(min(50, max(1, limit)))
                .all()
            )
            return {"sources": [source_out(s) for s in rows]}
        finally:
            db.close()

    @server.tool(
        name="analyze_audience_questions",
        description="READ-ONLY. Identify recurring audience questions and problems from brand profile and research signals.",
    )
    def analyze_audience_questions(brand_id: str | None = None) -> dict[str, Any]:
        from app.models import AudienceSignal

        user_id, workspace_id, _ = require_auth("research:read")
        db = SessionLocal()
        try:
            _, brand = get_membership_and_brand(db, user_id=user_id, workspace_id=workspace_id, brand_id=brand_id)
            ctx = load_context(db, brand.id)
            signals = (
                db.query(AudienceSignal)
                .filter(
                    AudienceSignal.workspace_id == workspace_id,
                    AudienceSignal.brand_id == brand.id,
                    AudienceSignal.signal_type.in_(["question", "problem"]),
                )
                .order_by(AudienceSignal.created_at.desc())
                .limit(20)
                .all()
            )
            return {
                "brand_id": brand.id,
                "profile_problems": ctx.get("problems", ""),
                "profile_questions": ctx.get("questions", ""),
                "researched_questions_and_problems": [
                    {"type": s.signal_type, "summary": s.summary, "source_url": s.source_url}
                    for s in signals
                ],
            }
        finally:
            db.close()

    # --- Content Creation ---
    @server.tool(
        name="generate_content",
        description="WRITE ACTION. Generate a platform-specific draft from an opportunity or topic.",
    )
    def generate_content(
        platform: str = "linkedin",
        content_format: str = "linkedin_post",
        opportunity_id: str | None = None,
        brand_id: str | None = None,
    ) -> dict[str, Any]:
        user_id, workspace_id, _ = require_auth("ideas:write")
        db = SessionLocal()
        try:
            _, brand = get_membership_and_brand(db, user_id=user_id, workspace_id=workspace_id, brand_id=brand_id)
            opp = (
                db.get(ContentOpportunity, opportunity_id)
                if opportunity_id
                else db.query(ContentOpportunity)
                .filter(ContentOpportunity.workspace_id == workspace_id, ContentOpportunity.brand_id == brand.id)
                .order_by(ContentOpportunity.research_date.desc())
                .first()
            )
            if opp is None or opp.workspace_id != workspace_id:
                raise ValueError("No opportunity found in this workspace. Run research first.")
            ideas = generate_ideas(db, opp, briefs=[{"platform": platform, "format": content_format}])
            source_map = {s.id: s for s in opp.sources}
            return {
                "draft": idea_out(ideas[0], [source_map[sid] for sid in (ideas[0].source_ids or []) if sid in source_map])
            }
        finally:
            db.close()

    @server.tool(
        name="generate_content_variations",
        description="WRITE ACTION. Generate multiple alternative angles and versions for a researched opportunity.",
    )
    def generate_content_variations(
        opportunity_id: str,
        platform: str = "linkedin",
        count: int = 3,
    ) -> dict[str, Any]:
        user_id, workspace_id, _ = require_auth("ideas:write")
        db = SessionLocal()
        try:
            opp = db.get(ContentOpportunity, opportunity_id)
            if opp is None or opp.workspace_id != workspace_id:
                raise ValueError("Opportunity not found in this workspace.")
            briefs = [{"platform": platform, "format": fmt} for fmt in ["educational", "founder_story", "opinion"][: max(1, min(3, count))]]
            ideas = generate_ideas(db, opp, briefs=briefs)
            source_map = {s.id: s for s in opp.sources}
            return {
                "variations": [
                    idea_out(idea, [source_map[sid] for sid in (idea.source_ids or []) if sid in source_map])
                    for idea in ideas
                ]
            }
        finally:
            db.close()

    @server.tool(
        name="rewrite_content",
        description="READ-ONLY PROPOSAL. Rewrite existing content while preserving its intended message and facts.",
    )
    def rewrite_content(content: str, tone: str = "conversational", instructions: str = "") -> dict[str, Any]:
        require_auth("ideas:write")
        cleaned = content.strip()
        if not cleaned:
            raise ValueError("content is required.")
        res = complete_json(
            f"Rewrite the content in a {tone} tone while preserving all facts. {instructions} Return JSON {{\"rewritten\": \"\"}}.",
            cleaned[:6000],
            "mcp rewrite_content",
        )
        rewritten = clean_ready_to_post(str((res.data or {}).get("rewritten") or cleaned))
        return {"rewritten": rewritten, "note": res.note}

    @server.tool(
        name="edit_content",
        description="WRITE ACTION. Apply requested changes to an existing draft in Content Radar.",
    )
    def edit_content(draft_id: str, instructions: str) -> dict[str, Any]:
        require_auth("ideas:write")
        db = SessionLocal()
        try:
            idea = db.get(ContentIdea, draft_id)
            if idea is None:
                raise ValueError("Draft not found.")
            _, workspace_id, _ = require_auth("ideas:write")
            if idea.workspace_id != workspace_id:
                raise PermissionError("Draft belongs to another workspace.")
            res = complete_json(
                f"Apply these edits to the draft while preserving factual accuracy: {instructions}. Return JSON {{\"body\": \"\"}}.",
                idea.body[:6000],
                "mcp edit_content",
            )
            new_body = clean_ready_to_post(str((res.data or {}).get("body") or idea.body))
            idea.body = new_body
            idea.updated_at = utcnow()
            snapshot_edit(db, idea)
            db.commit()
            db.refresh(idea)
            return {"draft": idea_out(idea), "note": res.note}
        finally:
            db.close()

    @server.tool(
        name="adapt_content_for_platform",
        description="WRITE/TRANSFORM. Adapt content for LinkedIn, X, Threads, Instagram, Facebook, or Bluesky.",
    )
    def adapt_content_for_platform(content: str, platform: str = "linkedin") -> dict[str, Any]:
        user_id, workspace_id, _ = require_auth("repurpose:write")
        db = SessionLocal()
        try:
            plat = normalize_buffer_service(platform) or "linkedin"
            analysis = analyze_source_post(content, "")
            voice = get_or_build_voice_profile(db, workspace_id, user_id)
            text, thread_posts = _generate_one_variant(plat, content, analysis, voice)
            evaluation = evaluate_variant(plat, text, thread_posts, content, analysis, voice)
            return {"platform": plat, "content": text, "thread_posts": thread_posts, "evaluation": evaluation}
        finally:
            db.close()

    @server.tool(
        name="generate_content_calendar",
        description="READ-ONLY PLAN. Create a suggested weekly content plan from researched opportunities and brand preferences.",
    )
    def generate_content_calendar(brand_id: str | None = None, days: int = 7) -> dict[str, Any]:
        user_id, workspace_id, _ = require_auth("research:read")
        db = SessionLocal()
        try:
            _, brand = get_membership_and_brand(db, user_id=user_id, workspace_id=workspace_id, brand_id=brand_id)
            opps = (
                db.query(ContentOpportunity)
                .filter(ContentOpportunity.workspace_id == workspace_id, ContentOpportunity.brand_id == brand.id)
                .order_by(ContentOpportunity.research_date.desc())
                .limit(min(14, max(1, days)))
                .all()
            )
            start = utcnow()
            slots = []
            for idx, opp in enumerate(opps):
                when = (start + timedelta(days=idx + 1)).date().isoformat()
                slots.append(
                    {
                        "date": when,
                        "opportunity_id": opp.id,
                        "topic": opp.topic,
                        "platform": (opp.platforms or ["linkedin"])[0],
                        "format": opp.suggested_format,
                    }
                )
            return {"brand_id": brand.id, "calendar": slots}
        finally:
            db.close()

    # --- Content Management ---
    @server.tool(name="create_draft", description="WRITE ACTION. Create a new draft in Content Radar.")
    def create_draft_tool(title: str, body: str, platform: str = "linkedin", brand_id: str | None = None) -> dict[str, Any]:
        user_id, workspace_id, _ = require_auth("ideas:write")
        db = SessionLocal()
        try:
            _, brand = get_membership_and_brand(db, user_id=user_id, workspace_id=workspace_id, brand_id=brand_id)
            cleaned = clean_ready_to_post(body)
            idea = ContentIdea(
                workspace_id=workspace_id,
                brand_id=brand.id,
                status="draft",
                title=trim_text(title, 140),
                platform=platform,
                format="linkedin_post" if platform == "linkedin" else "educational",
                body=cleaned,
            )
            db.add(idea)
            db.flush()
            db.add(ContentDraft(idea_id=idea.id, body=cleaned, snapshot={"title": title, "body": cleaned}, reason="mcp"))
            db.commit()
            db.refresh(idea)
            return {"draft": idea_out(idea)}
        finally:
            db.close()

    @server.tool(name="get_draft", description="READ-ONLY. Retrieve a draft by ID.")
    def get_draft(draft_id: str) -> dict[str, Any]:
        _, workspace_id, _ = require_auth("ideas:read")
        db = SessionLocal()
        try:
            idea = db.get(ContentIdea, draft_id)
            if idea is None or idea.workspace_id != workspace_id:
                raise ValueError("Draft not found.")
            return {"draft": idea_out(idea)}
        finally:
            db.close()

    @server.tool(name="update_draft", description="WRITE ACTION. Update a draft's title or body.")
    def update_draft(draft_id: str, title: str | None = None, body: str | None = None) -> dict[str, Any]:
        _, workspace_id, _ = require_auth("ideas:write")
        db = SessionLocal()
        try:
            idea = db.get(ContentIdea, draft_id)
            if idea is None or idea.workspace_id != workspace_id:
                raise ValueError("Draft not found.")
            if title is not None:
                idea.title = trim_text(title, 140)
            if body is not None:
                idea.body = clean_ready_to_post(body)
            idea.updated_at = utcnow()
            snapshot_edit(db, idea)
            db.commit()
            db.refresh(idea)
            return {"draft": idea_out(idea)}
        finally:
            db.close()

    @server.tool(name="list_drafts", description="READ-ONLY. List drafts in the workspace.")
    def list_drafts(status: str = "", brand_id: str | None = None, limit: int = 25) -> dict[str, Any]:
        _, workspace_id, _ = require_auth("ideas:read")
        db = SessionLocal()
        try:
            q = db.query(ContentIdea).filter(ContentIdea.workspace_id == workspace_id)
            if brand_id:
                q = q.filter(ContentIdea.brand_id == brand_id)
            if status.strip():
                q = q.filter(ContentIdea.status == status.strip())
            rows = q.order_by(ContentIdea.updated_at.desc()).limit(min(50, max(1, limit))).all()
            return {"drafts": [idea_out(r) for r in rows]}
        finally:
            db.close()

    @server.tool(name="delete_draft", description="WRITE ACTION (requires confirm=true). Delete a draft.")
    def delete_draft(draft_id: str, confirm: bool = False) -> dict[str, Any]:
        _, workspace_id, _ = require_auth("ideas:write")
        if not confirm:
            return {"deleted": False, "requires_confirmation": True, "message": "Pass confirm=true to delete this draft."}
        db = SessionLocal()
        try:
            idea = db.get(ContentIdea, draft_id)
            if idea is None or idea.workspace_id != workspace_id:
                raise ValueError("Draft not found.")
            db.delete(idea)
            db.commit()
            return {"deleted": True, "draft_id": draft_id}
        finally:
            db.close()

    @server.tool(name="approve_draft", description="WRITE ACTION. Approve a draft for publishing.")
    def approve_draft(draft_id: str, note: str = "") -> dict[str, Any]:
        user_id, workspace_id, _ = require_auth("ideas:write")
        db = SessionLocal()
        try:
            idea = db.get(ContentIdea, draft_id)
            if idea is None or idea.workspace_id != workspace_id:
                raise ValueError("Draft not found.")
            idea.status = "approved"
            idea.updated_at = utcnow()
            db.add(ContentApproval(idea_id=idea.id, user_id=user_id, decision="approved", note=note))
            db.commit()
            db.refresh(idea)
            return {"draft": idea_out(idea)}
        finally:
            db.close()

    @server.tool(name="reject_draft", description="WRITE ACTION. Mark a draft as needing review / rejected.")
    def reject_draft(draft_id: str, note: str = "") -> dict[str, Any]:
        user_id, workspace_id, _ = require_auth("ideas:write")
        db = SessionLocal()
        try:
            idea = db.get(ContentIdea, draft_id)
            if idea is None or idea.workspace_id != workspace_id:
                raise ValueError("Draft not found.")
            idea.status = "needs_review"
            idea.updated_at = utcnow()
            db.add(ContentApproval(idea_id=idea.id, user_id=user_id, decision="needs_review", note=note))
            db.commit()
            db.refresh(idea)
            return {"draft": idea_out(idea)}
        finally:
            db.close()

    @server.tool(name="get_content_library", description="READ-ONLY. Return existing brand content and approved drafts.")
    def get_content_library(brand_id: str | None = None) -> dict[str, Any]:
        from app.models import BrandContentItem

        user_id, workspace_id, _ = require_auth("ideas:read")
        db = SessionLocal()
        try:
            _, brand = get_membership_and_brand(db, user_id=user_id, workspace_id=workspace_id, brand_id=brand_id)
            items = (
                db.query(BrandContentItem)
                .filter(BrandContentItem.workspace_id == workspace_id, BrandContentItem.brand_id == brand.id)
                .all()
            )
            drafts = (
                db.query(ContentIdea)
                .filter(ContentIdea.workspace_id == workspace_id, ContentIdea.brand_id == brand.id)
                .order_by(ContentIdea.updated_at.desc())
                .limit(20)
                .all()
            )
            return {
                "existing_brand_content": [{"id": i.id, "title": i.title, "url": i.url, "platform": i.platform} for i in items],
                "drafts": [idea_out(d) for d in drafts],
            }
        finally:
            db.close()

    # --- Publishing ---
    @server.tool(
        name="publish_content",
        description="WRITE/PUBLISH (requires confirm=true and approved draft). Send an approved draft to Buffer as a draft or queued post.",
    )
    def publish_content(
        draft_id: str,
        channel_id: str,
        action: str = "draft",
        confirm: bool = False,
    ) -> dict[str, Any]:
        user_id, workspace_id, _ = require_auth("ideas:write")
        if not confirm:
            return {"sent": False, "requires_confirmation": True, "message": "Pass confirm=true after user approval."}
        db = SessionLocal()
        try:
            return buffer_adapter.send_post(
                db,
                workspace_id=workspace_id,
                user_id=user_id,
                idea_id=draft_id,
                channel_id=channel_id,
                action=action,
                confirm_publish=confirm,
            )
        finally:
            db.close()

    @server.tool(
        name="schedule_content",
        description="WRITE/SCHEDULE (requires confirm=true and approved draft). Schedule an approved draft via Buffer.",
    )
    def schedule_content(
        draft_id: str,
        channel_id: str,
        due_at: str | None = None,
        confirm: bool = False,
    ) -> dict[str, Any]:
        user_id, workspace_id, _ = require_auth("ideas:write")
        if not confirm:
            return {"scheduled": False, "requires_confirmation": True, "message": "Pass confirm=true to schedule."}
        db = SessionLocal()
        try:
            return buffer_adapter.send_post(
                db,
                workspace_id=workspace_id,
                user_id=user_id,
                idea_id=draft_id,
                channel_id=channel_id,
                action="schedule",
                due_at=due_at,
                confirm_publish=confirm,
            )
        finally:
            db.close()

    @server.tool(name="get_scheduled_posts", description="READ-ONLY. Retrieve scheduled posts from connected Buffer.")
    def get_scheduled_posts(limit: int = 30) -> dict[str, Any]:
        _, workspace_id, _ = require_auth("analytics:read")
        db = SessionLocal()
        try:
            return {"posts": buffer_adapter.list_posts(db, workspace_id, statuses=["scheduled"], limit=limit)}
        finally:
            db.close()

    @server.tool(name="get_publishing_queue", description="READ-ONLY. Retrieve scheduled and draft posts in Buffer.")
    def get_publishing_queue(limit: int = 30) -> dict[str, Any]:
        _, workspace_id, _ = require_auth("analytics:read")
        db = SessionLocal()
        try:
            return {"queue": buffer_adapter.list_posts(db, workspace_id, statuses=["scheduled", "draft"], limit=limit)}
        finally:
            db.close()

    @server.tool(name="cancel_scheduled_post", description="WRITE ACTION (requires confirm=true). Cancel a scheduled Buffer post.")
    def cancel_scheduled_post(provider_post_id: str, confirm: bool = False) -> dict[str, Any]:
        _, workspace_id, _ = require_auth("ideas:write")
        if not confirm:
            return {"cancelled": False, "requires_confirmation": True, "message": "Pass confirm=true to cancel post."}
        db = SessionLocal()
        try:
            return buffer_adapter.cancel_post(db, workspace_id, provider_post_id)
        finally:
            db.close()

    @server.tool(name="get_publishing_status", description="READ-ONLY. Check recent publishing jobs and statuses.")
    def get_publishing_status(limit: int = 20) -> dict[str, Any]:
        _, workspace_id, _ = require_auth("analytics:read")
        db = SessionLocal()
        try:
            jobs = (
                db.query(PublishingJob)
                .filter(PublishingJob.workspace_id == workspace_id)
                .order_by(PublishingJob.created_at.desc())
                .limit(min(50, max(1, limit)))
                .all()
            )
            return {
                "jobs": [
                    {
                        "id": j.id,
                        "provider": j.provider,
                        "idea_id": j.idea_id,
                        "action": j.action,
                        "status": j.status,
                        "provider_post_id": j.provider_post_id,
                        "error": j.error,
                    }
                    for j in jobs
                ]
            }
        finally:
            db.close()

    # --- Analytics ---
    @server.tool(name="get_content_performance", description="READ-ONLY. Retrieve available post performance data from Buffer.")
    def get_content_performance(limit: int = 30) -> dict[str, Any]:
        _, workspace_id, _ = require_auth("analytics:read")
        db = SessionLocal()
        try:
            posts = buffer_adapter.list_posts(db, workspace_id, statuses=["sent"], limit=limit)
            return {"posts": posts, "metrics_available": False, "note": "Only verified Buffer post fields are returned."}
        except BufferError as exc:
            return {"posts": [], "metrics_available": False, "note": str(exc)}
        finally:
            db.close()

    @server.tool(name="get_channel_analytics", description="READ-ONLY. Retrieve channel post volume breakdown from Buffer.")
    def get_channel_analytics() -> dict[str, Any]:
        _, workspace_id, _ = require_auth("analytics:read")
        db = SessionLocal()
        try:
            channels = buffer_adapter.list_channels(db, workspace_id)
            return {"channels": channels}
        finally:
            db.close()

    @server.tool(name="compare_content_performance", description="READ-ONLY. Compare published posts across connected platforms.")
    def compare_content_performance(limit: int = 30) -> dict[str, Any]:
        _, workspace_id, _ = require_auth("analytics:read")
        db = SessionLocal()
        try:
            posts = buffer_adapter.list_posts(db, workspace_id, statuses=["sent"], limit=limit)
            counts: dict[str, int] = {}
            for p in posts:
                plat = p.get("platform") or "unknown"
                counts[plat] = counts.get(plat, 0) + 1
            return {"posts_by_platform": counts, "total_posts": len(posts)}
        except BufferError as exc:
            return {"posts_by_platform": {}, "total_posts": 0, "note": str(exc)}
        finally:
            db.close()

    @server.tool(name="analyze_content_trends", description="READ-ONLY. Summarize recurring audience themes and recent posting trends.")
    def analyze_content_trends(brand_id: str | None = None) -> dict[str, Any]:
        from app.models import ConversationTheme

        user_id, workspace_id, _ = require_auth("analytics:read")
        db = SessionLocal()
        try:
            _, brand = get_membership_and_brand(db, user_id=user_id, workspace_id=workspace_id, brand_id=brand_id)
            themes = (
                db.query(ConversationTheme)
                .filter(ConversationTheme.workspace_id == workspace_id, ConversationTheme.brand_id == brand.id)
                .order_by(ConversationTheme.created_at.desc())
                .limit(10)
                .all()
            )
            return {
                "themes": [
                    {"title": t.title, "recurrence": t.recurrence, "coverage_status": t.coverage_status}
                    for t in themes
                ]
            }
        finally:
            db.close()

    @server.tool(name="suggest_content_improvements", description="READ-ONLY. Suggest improvements based on brand coverage gaps.")
    def suggest_content_improvements(brand_id: str | None = None) -> dict[str, Any]:
        user_id, workspace_id, _ = require_auth("analytics:read")
        db = SessionLocal()
        try:
            _, brand = get_membership_and_brand(db, user_id=user_id, workspace_id=workspace_id, brand_id=brand_id)
            opps = (
                db.query(ContentOpportunity)
                .filter(ContentOpportunity.workspace_id == workspace_id, ContentOpportunity.brand_id == brand.id)
                .order_by(ContentOpportunity.research_date.desc())
                .limit(5)
                .all()
            )
            return {
                "recommendations": [
                    {
                        "topic": o.topic,
                        "coverage_status": getattr(o, "coverage_status", "insufficient_evidence"),
                        "missing_angle": getattr(o, "missing_angle", ""),
                    }
                    for o in opps
                ]
            }
        finally:
            db.close()

    # --- Integrations ---
    @server.tool(name="list_integrations", description="READ-ONLY. List configured publishing integrations in the workspace.")
    def list_integrations_tool() -> dict[str, Any]:
        _, workspace_id, _ = require_auth("brand:read")
        db = SessionLocal()
        try:
            return {"integrations": [buffer_adapter.get_status(db, workspace_id)]}
        finally:
            db.close()

    @server.tool(name="connect_integration", description="INFO ONLY. Integrations must be connected via the secure UI or API endpoint so secrets are never passed through AI prompts.")
    def connect_integration_tool(provider: str = "buffer") -> dict[str, Any]:
        require_auth("brand:write")
        return {
            "connected": False,
            "message": f"For security, connect {provider} via Content Radar's Integrations page so API keys are encrypted server-side.",
        }

    @server.tool(name="disconnect_integration", description="WRITE ACTION (requires confirm=true). Disconnect an integration.")
    def disconnect_integration_tool(provider: str = "buffer", confirm: bool = False) -> dict[str, Any]:
        _, workspace_id, _ = require_auth("brand:write")
        if not confirm:
            return {"disconnected": False, "requires_confirmation": True}
        db = SessionLocal()
        try:
            return buffer_adapter.disconnect(db, workspace_id)
        finally:
            db.close()

    @server.tool(name="get_integration_status", description="READ-ONLY. Get status for a publishing integration.")
    def get_integration_status_tool(provider: str = "buffer") -> dict[str, Any]:
        _, workspace_id, _ = require_auth("brand:read")
        db = SessionLocal()
        try:
            return buffer_adapter.get_status(db, workspace_id)
        finally:
            db.close()

    @server.tool(name="list_connected_channels", description="READ-ONLY. List connected Buffer channels for this workspace.")
    def list_connected_channels_tool() -> dict[str, Any]:
        _, workspace_id, _ = require_auth("brand:read")
        db = SessionLocal()
        try:
            return {"channels": buffer_adapter.list_channels(db, workspace_id)}
        finally:
            db.close()
