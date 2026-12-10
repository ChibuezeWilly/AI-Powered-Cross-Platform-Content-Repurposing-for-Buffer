"""Content Radar MCP tools backed by existing application services and PostgreSQL."""

from __future__ import annotations

import logging
import math
import re
import threading
from datetime import datetime, timedelta, timezone
from typing import Any

from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.mcpserver import MCPServer
from sqlalchemy.orm import Session

from app.ai.llm import complete_json
from app.buffer.client import BufferError
from app.database import SessionLocal
from app.jobs import enqueue_research, run_research_job
from app.mcp.oauth import BUFFER_MCP_ENDPOINT, ContentRadarAccessToken
from app.models import (
    BrandProfile,
    ContentDraft,
    ContentIdea,
    ContentOpportunity,
    ContentPillar,
    Integration,
    JobRecord,
    Membership,
    ResearchRun,
    ResearchSource,
    utcnow,
)
from app.present import brand_out, idea_out, opportunity_out, source_out
from app.schemas import BrandWrite, PillarIn
from app.services.brands import save_brand
from app.services.content import generate_ideas, load_context
from app.services.repurpose import (
    _generate_one_variant,
    _workspace_platforms,
    analyze_source_post,
    create_repurpose_session,
    evaluate_variant,
    fetch_buffer_posts,
    generate_variants_for_session,
    get_or_build_voice_profile,
    normalize_buffer_service,
)
from app.textutil import clean_ready_to_post, trim_text

logger = logging.getLogger("contentradar.mcp.tools")


def _require_auth(required_scope: str) -> tuple[str, str, list[str]]:
    token = get_access_token()
    if token is None:
        raise PermissionError("Unauthorized: valid OAuth 2.0 Bearer token is required.")
    if isinstance(token, ContentRadarAccessToken):
        user_id = token.user_id
        workspace_id = token.workspace_id
    else:
        claims = getattr(token, "claims", {}) or {}
        user_id = str(claims.get("user_id") or "")
        workspace_id = str(claims.get("workspace_id") or "")
    if not user_id or not workspace_id:
        raise PermissionError("Unauthorized: token is missing user or workspace binding.")
    scopes = list(getattr(token, "scopes", []) or [])
    if required_scope and scopes and required_scope not in scopes:
        raise PermissionError(f"Insufficient scope: '{required_scope}' is required.")
    return user_id, workspace_id, scopes


def _get_membership_and_brand(
    db: Session,
    *,
    user_id: str,
    workspace_id: str,
    brand_id: str | None = None,
) -> tuple[Membership, BrandProfile]:
    membership = (
        db.query(Membership)
        .filter(Membership.user_id == user_id, Membership.workspace_id == workspace_id)
        .one_or_none()
    )
    if membership is None:
        raise PermissionError("Workspace membership not found or access revoked.")

    target_brand_id = brand_id or membership.active_brand_id
    brand: BrandProfile | None = None
    if target_brand_id:
        brand = db.get(BrandProfile, target_brand_id)
        if brand is not None and brand.workspace_id != workspace_id:
            raise PermissionError("Brand does not belong to the authorized workspace.")
    if brand is None:
        brand = (
            db.query(BrandProfile)
            .filter(BrandProfile.workspace_id == workspace_id)
            .order_by(BrandProfile.created_at.asc())
            .first()
        )
    if brand is None:
        raise ValueError("No brand profile exists in this workspace yet. Create one in Content Radar first.")
    return membership, brand


def _keyword_score(text: str, terms: list[str]) -> float:
    if not terms:
        return 1.0
    haystack = text.lower()
    hits = sum(1 for t in terms if t in haystack)
    return round(hits / max(1, len(terms)), 3)


def register_tools(server: MCPServer) -> None:
    """Register all Content Radar MCP tools on the given MCPServer instance."""

    @server.tool(
        name="get_brand_profile",
        description=(
            "READ-ONLY. Retrieve the authenticated workspace's brand profile from Content Radar, "
            "including business description, products/services, target audiences, audience problems "
            "and questions, topics of interest, content pillars, brand voice, preferred platforms, "
            "and words to use/avoid. Call this first before researching or drafting content."
        ),
    )
    def get_brand_profile(brand_id: str | None = None) -> dict[str, Any]:
        user_id, workspace_id, _ = _require_auth("brand:read")
        db = SessionLocal()
        try:
            _, brand = _get_membership_and_brand(db, user_id=user_id, workspace_id=workspace_id, brand_id=brand_id)
            return {"brand": brand_out(brand)}
        finally:
            db.close()

    @server.tool(
        name="update_brand_context",
        description=(
            "WRITE ACTION (requires confirm=true). Update permitted brand fields in Content Radar "
            "(business_description, product_description, industry, target_audience, problems, questions, "
            "topics, topics_to_avoid, tones, words_to_use, words_to_avoid, platforms, goals). "
            "Safety rule: When confirm=false (default), no data is written and a preview diff is returned "
            "so you can ask the user for explicit approval before calling again with confirm=true."
        ),
    )
    def update_brand_context(
        brand_id: str | None = None,
        industry: str | None = None,
        business_description: str | None = None,
        product_description: str | None = None,
        target_audience: list[str] | None = None,
        problems: str | None = None,
        questions: str | None = None,
        topics: list[str] | None = None,
        topics_to_avoid: list[str] | None = None,
        tones: list[str] | None = None,
        words_to_use: list[str] | None = None,
        words_to_avoid: list[str] | None = None,
        platforms: list[str] | None = None,
        goals: list[str] | None = None,
        confirm: bool = False,
    ) -> dict[str, Any]:
        user_id, workspace_id, _ = _require_auth("brand:write")
        db = SessionLocal()
        try:
            membership, brand = _get_membership_and_brand(
                db, user_id=user_id, workspace_id=workspace_id, brand_id=brand_id
            )
            current = brand_out(brand)
            proposed_changes: dict[str, Any] = {}
            updates = {
                "industry": industry,
                "business_description": business_description,
                "product_description": product_description,
                "target_audience": target_audience,
                "problems": problems,
                "questions": questions,
                "topics": topics,
                "topics_to_avoid": topics_to_avoid,
                "tones": tones,
                "words_to_use": words_to_use,
                "words_to_avoid": words_to_avoid,
                "platforms": platforms,
                "goals": goals,
            }
            for key, val in updates.items():
                if val is not None:
                    proposed_changes[key] = {"before": current.get(key), "after": val}

            if not proposed_changes:
                return {"updated": False, "message": "No fields were provided to update.", "brand": current}

            if not confirm:
                return {
                    "updated": False,
                    "requires_confirmation": True,
                    "message": (
                        "Confirmation required before overwriting brand configuration. "
                        "Show these proposed changes to the user and re-run with confirm=true once approved."
                    ),
                    "brand_id": brand.id,
                    "proposed_changes": proposed_changes,
                }

            merged_pillars = [
                PillarIn(name=p["name"], description=p.get("description", ""))
                for p in (current.get("pillars") or [])
                if p.get("name")
            ]
            payload = BrandWrite(
                name=current["name"],
                website=current.get("website", ""),
                industry=industry if industry is not None else current.get("industry", ""),
                business_description=(
                    business_description
                    if business_description is not None
                    else current.get("business_description", "")
                ),
                product_description=(
                    product_description
                    if product_description is not None
                    else current.get("product_description", "")
                ),
                target_audience=(
                    target_audience if target_audience is not None else list(current.get("target_audience") or [])
                ),
                characteristics=current.get("characteristics", ""),
                problems=problems if problems is not None else current.get("problems", ""),
                questions=questions if questions is not None else current.get("questions", ""),
                geographic_market=current.get("geographic_market", ""),
                pillars=merged_pillars,
                tones=tones if tones is not None else list(current.get("tones") or []),
                words_to_use=words_to_use if words_to_use is not None else list(current.get("words_to_use") or []),
                words_to_avoid=words_to_avoid if words_to_avoid is not None else list(current.get("words_to_avoid") or []),
                example_posts=list(current.get("example_posts") or []),
                topics=topics if topics is not None else list(current.get("topics") or []),
                topics_to_avoid=(
                    topics_to_avoid if topics_to_avoid is not None else list(current.get("topics_to_avoid") or [])
                ),
                goals=goals if goals is not None else list(current.get("goals") or []),
                platforms=platforms if platforms is not None else list(current.get("platforms") or []),
                time_window_hours=int(current.get("time_window_hours") or 72),
                rss_feeds=list(current.get("rss_feeds") or []),
                enable_hacker_news=bool(current.get("enable_hacker_news", True)),
                timezone=current.get("timezone") or "UTC",
                cadence=list(current.get("cadence") or []),
            )
            saved = save_brand(db, membership, payload, brand=brand)
            return {"updated": True, "brand": brand_out(saved)}
        finally:
            db.close()

    @server.tool(
        name="search_industry_research",
        description=(
            "READ-ONLY. Search Content Radar's existing research database for industry developments, "
            "opportunities, and verified sources. Supports keyword queries, topic filters, time windows "
            "(hours), source_type filtering (e.g. 'web', 'hn', 'rss', 'youtube'), relevance scoring, and pagination."
        ),
    )
    def search_industry_research(
        query: str = "",
        topic: str = "",
        time_window_hours: int | None = None,
        source_type: str = "",
        brand_id: str | None = None,
        page: int = 1,
        page_size: int = 10,
    ) -> dict[str, Any]:
        user_id, workspace_id, _ = _require_auth("research:read")
        page = max(1, page)
        page_size = min(25, max(1, page_size))
        db = SessionLocal()
        try:
            _, brand = _get_membership_and_brand(db, user_id=user_id, workspace_id=workspace_id, brand_id=brand_id)
            opp_query = db.query(ContentOpportunity).filter(
                ContentOpportunity.workspace_id == workspace_id,
                ContentOpportunity.brand_id == brand.id,
            )
            src_query = db.query(ResearchSource).filter(
                ResearchSource.workspace_id == workspace_id,
                ResearchSource.brand_id == brand.id,
            )
            if time_window_hours is not None and time_window_hours > 0:
                cutoff = utcnow() - timedelta(hours=time_window_hours)
                opp_query = opp_query.filter(ContentOpportunity.research_date >= cutoff)
                src_query = src_query.filter(ResearchSource.retrieved_at >= cutoff)
            if source_type.strip():
                src_query = src_query.filter(ResearchSource.source_type == source_type.strip().lower())

            terms = [t.lower() for t in re.split(r"\s+", f"{query} {topic}".strip()) if t]
            opps = opp_query.order_by(ContentOpportunity.research_date.desc()).limit(150).all()
            sources = src_query.order_by(ResearchSource.retrieved_at.desc()).limit(150).all()

            scored_opps = []
            for opp in opps:
                text = f"{opp.topic} {opp.explanation} {opp.why_it_matters} {opp.audience_reason}"
                kw = _keyword_score(text, terms)
                if terms and kw == 0:
                    continue
                if source_type.strip():
                    matching_src = [s for s in opp.sources if s.source_type == source_type.strip().lower()]
                    if not matching_src:
                        continue
                base_score = float((opp.scores or {}).get("overall", 0.5))
                combined = round((base_score * 0.6) + (kw * 0.4), 3)
                item = opportunity_out(opp)
                item["relevance_score"] = combined
                scored_opps.append(item)

            scored_opps.sort(key=lambda x: x["relevance_score"], reverse=True)

            scored_sources = []
            for src in sources:
                text = f"{src.title} {src.excerpt} {src.domain}"
                kw = _keyword_score(text, terms)
                if terms and kw == 0:
                    continue
                item = source_out(src)
                item["relevance_score"] = kw
                scored_sources.append(item)
            scored_sources.sort(key=lambda x: x["relevance_score"], reverse=True)

            start = (page - 1) * page_size
            end = start + page_size
            return {
                "brand_id": brand.id,
                "page": page,
                "page_size": page_size,
                "total_opportunities": len(scored_opps),
                "total_sources": len(scored_sources),
                "opportunities": scored_opps[start:end],
                "sources": scored_sources[start:end],
            }
        finally:
            db.close()

    @server.tool(
        name="get_trending_topics",
        description=(
            "READ-ONLY. Return emerging topics, high-scoring opportunities, and recent source clusters "
            "for the authenticated brand within a time window (default 168 hours / 7 days)."
        ),
    )
    def get_trending_topics(
        brand_id: str | None = None,
        time_window_hours: int = 168,
        limit: int = 10,
    ) -> dict[str, Any]:
        user_id, workspace_id, _ = _require_auth("research:read")
        limit = min(25, max(1, limit))
        db = SessionLocal()
        try:
            _, brand = _get_membership_and_brand(db, user_id=user_id, workspace_id=workspace_id, brand_id=brand_id)
            cutoff = utcnow() - timedelta(hours=max(1, time_window_hours))
            opps = (
                db.query(ContentOpportunity)
                .filter(
                    ContentOpportunity.workspace_id == workspace_id,
                    ContentOpportunity.brand_id == brand.id,
                    ContentOpportunity.research_date >= cutoff,
                )
                .order_by(ContentOpportunity.research_date.desc())
                .limit(60)
                .all()
            )
            ranked = sorted(
                opps,
                key=lambda o: float((o.scores or {}).get("overall", 0.0)),
                reverse=True,
            )[:limit]
            return {
                "brand_id": brand.id,
                "time_window_hours": time_window_hours,
                "trending_topics": [
                    {
                        "opportunity_id": opp.id,
                        "topic": opp.topic,
                        "why_it_matters": opp.why_it_matters,
                        "overall_score": float((opp.scores or {}).get("overall", 0.0)),
                        "platforms": list(opp.platforms or []),
                        "source_count": len(opp.sources or []),
                        "research_date": opp.research_date.isoformat() if opp.research_date else None,
                    }
                    for opp in ranked
                ],
            }
        finally:
            db.close()

    @server.tool(
        name="get_research_sources",
        description=(
            "READ-ONLY. Retrieve verified research sources (titles, URLs, publication dates, excerpts, "
            "and source types) for the authenticated brand or a specific research run, with pagination."
        ),
    )
    def get_research_sources(
        run_id: str | None = None,
        brand_id: str | None = None,
        source_type: str = "",
        page: int = 1,
        page_size: int = 15,
    ) -> dict[str, Any]:
        user_id, workspace_id, _ = _require_auth("research:read")
        page = max(1, page)
        page_size = min(40, max(1, page_size))
        db = SessionLocal()
        try:
            _, brand = _get_membership_and_brand(db, user_id=user_id, workspace_id=workspace_id, brand_id=brand_id)
            query = db.query(ResearchSource).filter(
                ResearchSource.workspace_id == workspace_id,
                ResearchSource.brand_id == brand.id,
            )
            if run_id:
                query = query.filter(ResearchSource.run_id == run_id)
            if source_type.strip():
                query = query.filter(ResearchSource.source_type == source_type.strip().lower())
            total = query.count()
            rows = (
                query.order_by(ResearchSource.retrieved_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
                .all()
            )
            return {
                "brand_id": brand.id,
                "page": page,
                "page_size": page_size,
                "total": total,
                "sources": [source_out(row) for row in rows],
            }
        finally:
            db.close()

    @server.tool(
        name="research_topic",
        description=(
            "WRITE/JOB ACTION. Initiate or retrieve industry research on a specific topic using Content Radar's "
            "existing research pipeline and background jobs. If a completed run for the same topic already ran "
            "recently and force_new=false, returns that existing run and its opportunities; otherwise queues a new run."
        ),
    )
    async def research_topic(
        topic: str,
        brand_id: str | None = None,
        force_new: bool = False,
        run_inline_now: bool = False,
    ) -> dict[str, Any]:
        user_id, workspace_id, _ = _require_auth("research:write")
        cleaned_topic = topic.strip()
        if not cleaned_topic:
            raise ValueError("topic is required.")
        db = SessionLocal()
        try:
            _, brand = _get_membership_and_brand(db, user_id=user_id, workspace_id=workspace_id, brand_id=brand_id)
            if not force_new:
                recent_cutoff = utcnow() - timedelta(hours=12)
                recent_runs = (
                    db.query(ResearchRun)
                    .filter(
                        ResearchRun.workspace_id == workspace_id,
                        ResearchRun.brand_id == brand.id,
                        ResearchRun.status == "completed",
                        ResearchRun.created_at >= recent_cutoff,
                    )
                    .order_by(ResearchRun.created_at.desc())
                    .limit(10)
                    .all()
                )
                for existing in recent_runs:
                    topics = [str(t).lower() for t in (existing.config or {}).get("focus_topics") or []]
                    if cleaned_topic.lower() in topics:
                        opps = (
                            db.query(ContentOpportunity)
                            .filter(ContentOpportunity.run_id == existing.id)
                            .all()
                        )
                        return {
                            "reused_existing": True,
                            "run_id": existing.id,
                            "status": existing.status,
                            "opportunities": [opportunity_out(o) for o in opps[:10]],
                        }

            run = ResearchRun(
                workspace_id=workspace_id,
                brand_id=brand.id,
                status="queued",
                stage="queued",
                progress=0,
                config={"focus_topics": [cleaned_topic]},
                execution="inline" if run_inline_now else "arq",
            )
            db.add(run)
            db.flush()
            job = JobRecord(workspace_id=workspace_id, research_run_id=run.id, task_name="research_run", status="queued")
            db.add(job)
            db.commit()
            db.refresh(run)
            run_id = run.id
        finally:
            db.close()

        if run_inline_now:
            run_research_job(run_id, expected_execution="inline")
            db = SessionLocal()
            try:
                finished = db.get(ResearchRun, run_id)
                opps = db.query(ContentOpportunity).filter(ContentOpportunity.run_id == run_id).all()
                return {
                    "reused_existing": False,
                    "run_id": run_id,
                    "status": finished.status if finished else "unknown",
                    "opportunities": [opportunity_out(o) for o in opps[:10]],
                }
            finally:
                db.close()

        execution = await enqueue_research(run_id)
        if execution == "inline":
            db = SessionLocal()
            try:
                r = db.get(ResearchRun, run_id)
                if r is not None:
                    r.execution = "inline"
                    db.commit()
            finally:
                db.close()
            thread = threading.Thread(
                target=run_research_job,
                args=(run_id, "inline"),
                daemon=True,
                name=f"mcp-research-{run_id[:8]}",
            )
            thread.start()

        return {
            "reused_existing": False,
            "run_id": run_id,
            "status": "queued",
            "execution": execution,
            "message": "Research run started. Use get_content_opportunities or get_research_sources to inspect results.",
        }

    @server.tool(
        name="get_audience_insights",
        description=(
            "READ-ONLY. Return the brand's target audiences, characteristics, audience problems, "
            "audience questions, geographic market, and recent research-backed audience insights."
        ),
    )
    def get_audience_insights(brand_id: str | None = None) -> dict[str, Any]:
        user_id, workspace_id, _ = _require_auth("brand:read")
        db = SessionLocal()
        try:
            _, brand = _get_membership_and_brand(db, user_id=user_id, workspace_id=workspace_id, brand_id=brand_id)
            profile = brand_out(brand)
            opps = (
                db.query(ContentOpportunity)
                .filter(
                    ContentOpportunity.workspace_id == workspace_id,
                    ContentOpportunity.brand_id == brand.id,
                )
                .order_by(ContentOpportunity.research_date.desc())
                .limit(10)
                .all()
            )
            return {
                "brand_id": brand.id,
                "target_audience": profile.get("target_audience", []),
                "characteristics": profile.get("characteristics", ""),
                "problems": profile.get("problems", ""),
                "questions": profile.get("questions", ""),
                "geographic_market": profile.get("geographic_market", ""),
                "recent_audience_opportunities": [
                    {
                        "opportunity_id": o.id,
                        "topic": o.topic,
                        "audience_reason": o.audience_reason,
                        "why_it_matters": o.why_it_matters,
                    }
                    for o in opps
                    if o.audience_reason or o.why_it_matters
                ],
            }
        finally:
            db.close()

    @server.tool(
        name="get_content_opportunities",
        description=(
            "READ-ONLY. Return ranked content opportunities for the authenticated brand based on recent "
            "industry developments, audience questions, content pillars, and brand positioning."
        ),
    )
    def get_content_opportunities(
        brand_id: str | None = None,
        status: str = "",
        pillar_id: str | None = None,
        limit: int = 10,
    ) -> dict[str, Any]:
        user_id, workspace_id, _ = _require_auth("research:read")
        limit = min(25, max(1, limit))
        db = SessionLocal()
        try:
            _, brand = _get_membership_and_brand(db, user_id=user_id, workspace_id=workspace_id, brand_id=brand_id)
            query = db.query(ContentOpportunity).filter(
                ContentOpportunity.workspace_id == workspace_id,
                ContentOpportunity.brand_id == brand.id,
            )
            if status.strip():
                query = query.filter(ContentOpportunity.status == status.strip())
            if pillar_id:
                query = query.filter(ContentOpportunity.pillar_id == pillar_id)
            rows = query.order_by(ContentOpportunity.research_date.desc()).limit(limit).all()
            return {
                "brand_id": brand.id,
                "opportunities": [opportunity_out(row) for row in rows],
            }
        finally:
            db.close()

    @server.tool(
        name="analyze_content_performance",
        description=(
            "READ-ONLY. Analyze available Buffer post performance data in Content Radar. Returns actual "
            "retrieved posts, engagement metrics where provided by Buffer, platform breakdown, and concrete "
            "recommendations. Never invents metrics. If Buffer is not connected in Content Radar, informs "
            "you to query the official Buffer MCP server directly."
        ),
    )
    def analyze_content_performance(platform: str = "", limit: int = 30) -> dict[str, Any]:
        user_id, workspace_id, _ = _require_auth("analytics:read")
        db = SessionLocal()
        try:
            integration = (
                db.query(Integration)
                .filter(Integration.workspace_id == workspace_id, Integration.provider == "buffer")
                .one_or_none()
            )
            if integration is None or integration.status != "connected":
                return {
                    "buffer_api_connected_in_content_radar": False,
                    "posts_analyzed": 0,
                    "message": (
                        "Buffer API is not connected inside Content Radar for this workspace. "
                        f"Use the official Buffer MCP server ({BUFFER_MCP_ENDPOINT}) in your AI assistant "
                        "to inspect Buffer posts and analytics directly."
                    ),
                }
            try:
                posts = fetch_buffer_posts(
                    db,
                    workspace_id,
                    statuses=["sent"],
                    platform=platform.strip().lower() or None,
                    limit=min(50, max(1, limit)),
                )
            except BufferError as exc:
                return {
                    "buffer_api_connected_in_content_radar": True,
                    "posts_analyzed": 0,
                    "error": str(exc),
                }

            by_platform: dict[str, int] = {}
            with_engagement: list[dict[str, Any]] = []
            for p in posts:
                plat = p.get("platform") or "unknown"
                by_platform[plat] = by_platform.get(plat, 0) + 1
                if p.get("engagement"):
                    with_engagement.append(
                        {
                            "id": p.get("id"),
                            "platform": plat,
                            "published_at": p.get("published_at"),
                            "excerpt": trim_text(p.get("text") or "", 180),
                            "engagement": p.get("engagement"),
                        }
                    )

            return {
                "buffer_api_connected_in_content_radar": True,
                "posts_analyzed": len(posts),
                "platform_breakdown": by_platform,
                "posts_with_engagement_metrics": with_engagement[:10],
                "recent_posts": [
                    {
                        "id": p.get("id"),
                        "platform": p.get("platform"),
                        "channel_name": p.get("channel_name"),
                        "published_at": p.get("published_at"),
                        "excerpt": trim_text(p.get("text") or "", 200),
                    }
                    for p in posts[:10]
                ],
                "note": (
                    "Only actual metrics returned by Buffer are included. "
                    if with_engagement
                    else "Buffer did not return engagement counters for these posts; only post metadata and copy are shown."
                ),
            }
        finally:
            db.close()

    @server.tool(
        name="generate_content_ideas",
        description=(
            "WRITE ACTION. Generate content ideas and ready-to-review drafts using Content Radar's "
            "existing content generation pipeline, grounded in brand voice and verified opportunity sources."
        ),
    )
    def generate_content_ideas_tool(
        opportunity_id: str | None = None,
        brand_id: str | None = None,
        platform: str = "linkedin",
        content_format: str = "educational",
        count: int = 3,
    ) -> dict[str, Any]:
        user_id, workspace_id, _ = _require_auth("ideas:write")
        count = min(5, max(1, count))
        db = SessionLocal()
        try:
            _, brand = _get_membership_and_brand(db, user_id=user_id, workspace_id=workspace_id, brand_id=brand_id)
            opp: ContentOpportunity | None = None
            if opportunity_id:
                opp = db.get(ContentOpportunity, opportunity_id)
                if opp is None or opp.workspace_id != workspace_id:
                    raise ValueError("Content opportunity not found in this workspace.")
            else:
                opp = (
                    db.query(ContentOpportunity)
                    .filter(
                        ContentOpportunity.workspace_id == workspace_id,
                        ContentOpportunity.brand_id == brand.id,
                    )
                    .order_by(ContentOpportunity.research_date.desc())
                    .first()
                )
            if opp is None:
                raise ValueError("No researched opportunities found for this brand yet. Run research_topic first.")

            briefs = [{"platform": platform, "format": content_format} for _ in range(count)]
            ideas = generate_ideas(db, opp, briefs=briefs)
            source_map = {s.id: s for s in opp.sources}
            return {
                "opportunity_id": opp.id,
                "ideas": [idea_out(idea, [source_map[sid] for sid in (idea.source_ids or []) if sid in source_map]) for idea in ideas],
            }
        finally:
            db.close()

    @server.tool(
        name="create_content_draft",
        description=(
            "WRITE ACTION (creates a Content Radar draft, does NOT publish to Buffer). Create a single "
            "structured content draft using brand voice, target audience, platform, relevant research, "
            "content pillar, objective, and custom instructions. Present the draft to the user for review "
            "and use Buffer MCP only after explicit user approval."
        ),
    )
    def create_content_draft(
        platform: str = "linkedin",
        topic: str = "",
        content_format: str = "educational",
        pillar_id: str | None = None,
        objective: str = "",
        instructions: str = "",
        opportunity_id: str | None = None,
        brand_id: str | None = None,
    ) -> dict[str, Any]:
        user_id, workspace_id, _ = _require_auth("ideas:write")
        db = SessionLocal()
        try:
            _, brand = _get_membership_and_brand(db, user_id=user_id, workspace_id=workspace_id, brand_id=brand_id)
            ctx = load_context(db, brand.id)
            opp: ContentOpportunity | None = None
            if opportunity_id:
                opp = db.get(ContentOpportunity, opportunity_id)
                if opp is None or opp.workspace_id != workspace_id:
                    raise ValueError("Content opportunity not found in this workspace.")

            pillar: ContentPillar | None = None
            if pillar_id:
                pillar = db.get(ContentPillar, pillar_id)
                if pillar is None or pillar.brand_id != brand.id:
                    raise ValueError("Content pillar not found for this brand.")

            sources = list(opp.sources) if opp else []
            if not sources:
                sources = (
                    db.query(ResearchSource)
                    .filter(ResearchSource.workspace_id == workspace_id, ResearchSource.brand_id == brand.id)
                    .order_by(ResearchSource.retrieved_at.desc())
                    .limit(4)
                    .all()
                )

            import json

            system = (
                "Write one ready-to-publish social post draft grounded in the brand context and supplied research excerpts. "
                "Return JSON with keys: title, core_message, hook, talking_points (list), cta, hashtags (list), body. "
                "Keep body strictly as clean post copy without raw markdown headings or URL dumps. "
                "Never invent numbers or unsupported claims."
            )
            user_prompt = json.dumps(
                {
                    "platform": platform,
                    "format": content_format,
                    "topic": topic or (opp.topic if opp else brand.name),
                    "objective": objective,
                    "instructions": instructions,
                    "pillar": pillar.name if pillar else "",
                    "brand": ctx["name"],
                    "audience": ctx["audience"],
                    "tones": ctx.get("tones", []),
                    "words_to_use": list(brand.voice.words_to_use or []) if brand.voice else [],
                    "words_to_avoid": list(brand.voice.words_to_avoid or []) if brand.voice else [],
                    "sources": [
                        {"id": s.id, "title": s.title, "url": s.url, "excerpt": trim_text(s.excerpt, 350)}
                        for s in sources
                    ],
                }
            )
            llm_res = complete_json(system, user_prompt, "mcp create_content_draft")
            data = llm_res.data or {}
            title = trim_text(str(data.get("title") or topic or (opp.topic if opp else "Draft post")), 140)
            core_message = str(data.get("core_message") or objective or title)
            hook = str(data.get("hook") or f"Here is a practical perspective on {title}:")
            talking_points = [str(p) for p in (data.get("talking_points") or [])][:5]
            cta = str(data.get("cta") or "What is your team seeing here?")
            hashtags = [re.sub(r"[^A-Za-z0-9]", "", str(t)) for t in (data.get("hashtags") or []) if t][:3]
            body = clean_ready_to_post(str(data.get("body") or f"{hook}\n\n{core_message}\n\n{cta}"))

            idea = ContentIdea(
                workspace_id=workspace_id,
                brand_id=brand.id,
                opportunity_id=opp.id if opp else None,
                pillar_id=pillar.id if pillar else (opp.pillar_id if opp else None),
                status="draft",
                title=title,
                core_message=core_message,
                target_audience=ctx["audience"],
                audience_problem=ctx["problems"],
                angle=objective or content_format,
                hook=hook,
                talking_points=talking_points,
                cta=cta,
                hashtags=hashtags,
                platform=platform,
                format=content_format,
                body=body,
                source_ids=[s.id for s in sources],
                generation_meta={"origin": "mcp_create_content_draft"},
            )
            db.add(idea)
            db.flush()
            db.add(ContentDraft(idea_id=idea.id, body=body, snapshot={"title": title, "body": body}, reason="mcp_draft"))
            db.commit()
            db.refresh(idea)
            return {
                "draft": idea_out(idea, sources),
                "note": "Draft saved in Content Radar with status='draft'. Present to the user before creating a Buffer draft.",
            }
        finally:
            db.close()

    @server.tool(
        name="repurpose_content",
        description=(
            "WRITE/TRANSFORM ACTION. Repurpose existing content into platform-native variations "
            "(e.g. linkedin, x, threads, bluesky) while preserving the original meaning and the user's "
            "writing voice profile. Reuses Content Radar's existing repurposing pipeline."
        ),
    )
    def repurpose_content(
        content: str,
        target_platforms: list[str] | None = None,
        source_platform: str = "",
        tone_override: str | None = None,
    ) -> dict[str, Any]:
        user_id, workspace_id, _ = _require_auth("repurpose:write")
        cleaned = content.strip()
        if not cleaned:
            raise ValueError("content is required.")
        requested = [
            normalize_buffer_service(p)
            for p in (target_platforms or ["linkedin", "x", "threads"])
            if p and p.strip()
        ]
        requested = list(dict.fromkeys(requested)) or ["linkedin", "x"]

        db = SessionLocal()
        try:
            available = _workspace_platforms(db, workspace_id)
            if available and all(p in available for p in requested):
                session = create_repurpose_session(
                    db,
                    workspace_id=workspace_id,
                    user_id=user_id,
                    payload={
                        "source_type": "manual",
                        "source_platform": source_platform,
                        "source_channel_name": "MCP",
                        "original_content": cleaned,
                        "selected_platforms": requested,
                    },
                )
                session = generate_variants_for_session(db, session, platforms=requested)
                return {
                    "session_id": session.id,
                    "analysis": session.analysis,
                    "variants": [
                        {
                            "id": v.id,
                            "platform": v.platform,
                            "content": v.edited_content if v.edited_content is not None else v.generated_content,
                            "thread_posts": list(v.thread_posts or []),
                            "evaluation": v.evaluation or {},
                        }
                        for v in session.variants
                    ],
                }

            # Fallback when Buffer channels aren't synced in Content Radar (e.g. using Buffer MCP separately)
            analysis = analyze_source_post(cleaned, source_platform)
            voice = get_or_build_voice_profile(db, workspace_id, user_id)
            variants = []
            for platform in requested:
                text, thread_posts = _generate_one_variant(
                    platform,
                    cleaned,
                    analysis,
                    voice,
                    tone_override=tone_override,
                )
                evaluation = evaluate_variant(platform, text, thread_posts, cleaned, analysis, voice)
                variants.append(
                    {
                        "platform": platform,
                        "content": text,
                        "thread_posts": thread_posts,
                        "evaluation": evaluation,
                    }
                )
            return {"session_id": None, "analysis": analysis, "variants": variants}
        finally:
            db.close()

    from app.mcp.tools_extended import register_extended_tools

    register_extended_tools(server, _require_auth, _get_membership_and_brand)
