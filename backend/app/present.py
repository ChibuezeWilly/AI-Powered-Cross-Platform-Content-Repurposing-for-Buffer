from datetime import datetime
import re

from app.security import decrypt_json
from app.textutil import clean_ready_to_post, strip_markdown

from app.models import (
    BrandProfile,
    BufferChannel,
    BufferOrganization,
    BufferSyncRecord,
    ContentDraft,
    ContentIdea,
    ContentOpportunity,
    GapRecommendation,
    Integration,
    Membership,
    RepurposedVariant,
    RepurposeSession,
    ResearchReport,
    ResearchRun,
    ResearchSource,
    User,
    VoiceProfile,
    Workspace,
)


def iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.isoformat()


def user_out(user: User) -> dict:
    return {"id": user.id, "email": user.email, "name": user.name}


def workspace_out(workspace: Workspace, membership: Membership) -> dict:
    return {
        "id": workspace.id,
        "name": workspace.name,
        "role": membership.role,
        "active_brand_id": membership.active_brand_id,
    }


def brand_out(brand: BrandProfile) -> dict:
    audience = brand.audience
    voice = brand.voice
    prefs = brand.preferences
    return {
        "id": brand.id,
        "workspace_id": brand.workspace_id,
        "name": brand.name,
        "website": brand.website,
        "industry": brand.industry,
        "brand_type": getattr(brand, "brand_type", "business"),
        "is_demo": bool(getattr(brand, "is_demo", False)),
        "business_description": brand.business_description,
        "product_description": brand.product_description,
        "onboarding_completed": brand.onboarding_completed,
        "target_audience": [
            item.strip()
            for item in (audience.target_audience or "").replace("\r", "\n").replace(",", "\n").split("\n")
            if item.strip()
        ] if audience else [],
        "characteristics": audience.characteristics if audience else "",
        "problems": audience.problems if audience else "",
        "questions": audience.questions if audience else "",
        "geographic_market": audience.geographic_market if audience else "",
        "pillars": [
            {"id": pillar.id, "name": pillar.name, "description": pillar.description, "position": pillar.position}
            for pillar in brand.pillars
        ],
        "tones": list(voice.tones or []) if voice else [],
        "writing_style": getattr(voice, "writing_style", "") if voice else "",
        "words_to_use": list(voice.words_to_use or []) if voice else [],
        "words_to_avoid": list(voice.words_to_avoid or []) if voice else [],
        "example_posts": list(voice.example_posts or []) if voice else [],
        "topics": list(prefs.topics or []) if prefs else [],
        "topics_to_avoid": list(prefs.topics_to_avoid or []) if prefs else [],
        "goals": list(prefs.goals or []) if prefs else [],
        "platforms": list(prefs.platforms or []) if prefs else [],
        "time_window_hours": prefs.time_window_hours if prefs else 72,
        "rss_feeds": list(prefs.rss_feeds or []) if prefs else [],
        "enable_hacker_news": prefs.enable_hacker_news if prefs else True,
        "timezone": prefs.timezone if prefs else "UTC",
        "cadence": list(prefs.cadence or []) if prefs else [],
    }


def source_out(source: ResearchSource) -> dict:
    return {
        "id": source.id,
        "title": source.title,
        "url": source.url,
        "domain": source.domain,
        "published_at": iso(source.published_at),
        "author": source.author,
        "excerpt": source.excerpt,
        "source_type": source.source_type,
        "date_precision": source.date_precision,
        "is_sample": source.is_sample,
        "fetch_status": source.fetch_status,
    }


def run_out(run: ResearchRun) -> dict:
    config = dict(run.config or {})
    config.pop("pending_items", None)
    config.pop("allow_retry", None)
    return {
        "id": run.id,
        "brand_id": run.brand_id,
        "title": getattr(run, "title", "") or "",
        "research_type": getattr(run, "research_type", "topic") or "topic",
        "status": run.status,
        "stage": run.stage,
        "progress": run.progress,
        "stages_completed": list(run.stages_completed or []),
        "sources_discovered": getattr(run, "sources_discovered", 0) or 0,
        "sources_fetched": getattr(run, "sources_fetched", 0) or 0,
        "sources_processed": getattr(run, "sources_processed", 0) or 0,
        "sources_rejected": getattr(run, "sources_rejected", 0) or 0,
        "insights_extracted": getattr(run, "insights_extracted", 0) or 0,
        "opportunities_generated": getattr(run, "opportunities_generated", 0) or 0,
        "retry_count": getattr(run, "retry_count", 0) or 0,
        "limitations": list(run.limitations or []),
        "error": run.error,
        "token_usage": run.token_usage or {},
        "execution": run.execution,
        "config": config,
        "created_at": iso(run.created_at),
        "started_at": iso(run.started_at),
        "finished_at": iso(run.finished_at),
    }


def opportunity_out(opportunity: ContentOpportunity) -> dict:
    return {
        "id": opportunity.id,
        "run_id": opportunity.run_id,
        "brand_id": opportunity.brand_id,
        "pillar_id": opportunity.pillar_id,
        "topic": opportunity.topic,
        "explanation": opportunity.explanation,
        "why_it_matters": opportunity.why_it_matters,
        "audience_reason": opportunity.audience_reason,
        "angles": list(opportunity.angles or []),
        "platforms": list(opportunity.platforms or []),
        "suggested_format": opportunity.suggested_format,
        "scores": opportunity.scores or {},
        "score_explanation": opportunity.score_explanation,
        "evidence": list(opportunity.evidence or []),
        "status": opportunity.status,
        "theme_id": getattr(opportunity, "theme_id", None),
        "coverage_status": getattr(opportunity, "coverage_status", "insufficient_evidence"),
        "coverage_explanation": getattr(opportunity, "coverage_explanation", ""),
        "missing_angle": getattr(opportunity, "missing_angle", ""),
        "confidence": getattr(opportunity, "confidence", "moderate"),
        "limitations": list(getattr(opportunity, "limitations", None) or []),
        "matched_brand_content": list(getattr(opportunity, "matched_brand_content", None) or []),
        "research_date": iso(opportunity.research_date),
        "sources": [source_out(source) for source in opportunity.sources],
    }


def report_out(report: ResearchReport) -> dict:
    return {
        "id": report.id,
        "run_id": report.run_id,
        "title": report.title,
        "body": report.body,
        "highlights": list(report.highlights or []),
        "created_at": iso(report.created_at),
    }


def _clean_talking_points(points: list) -> list[str]:
    cleaned: list[str] = []
    for item in points or []:
        text = str(item).strip()
        if not text or text.lower().startswith("inference:") or text.lower().startswith("no excerpt was stored"):
            continue
        text = re.sub(r"(?i)^From\s+[\w.-]+\.[a-z]{2,}(?:\s*\([^)]*\))?\s*:\s*", "", text)
        text = strip_markdown(text)
        if text:
            cleaned.append(text)
    return cleaned


def idea_out(idea: ContentIdea, sources: list[ResearchSource] | None = None) -> dict:
    core = re.sub(r"(?i)^Inference:\s*", "", idea.core_message or "").strip()
    return {
        "id": idea.id,
        "brand_id": idea.brand_id,
        "opportunity_id": idea.opportunity_id,
        "pillar_id": idea.pillar_id,
        "status": idea.status,
        "title": idea.title,
        "core_message": core,
        "target_audience": idea.target_audience,
        "audience_problem": idea.audience_problem,
        "angle": idea.angle,
        "hook": idea.hook,
        "talking_points": _clean_talking_points(list(idea.talking_points or [])),
        "cta": idea.cta,
        "hashtags": list(idea.hashtags or []),
        "platform": idea.platform,
        "format": idea.format,
        "body": clean_ready_to_post(idea.body),
        "rich_content": getattr(idea, "rich_content", None) or {},
        "brief": getattr(idea, "brief", None) or {},
        "notes": idea.notes,
        "source_ids": list(idea.source_ids or []),
        "sources": [source_out(source) for source in (sources or [])],
        "generation_meta": idea.generation_meta or {},
        "created_at": iso(idea.created_at),
        "updated_at": iso(idea.updated_at),
    }


def draft_out(draft: ContentDraft) -> dict:
    return {
        "id": draft.id,
        "body": draft.body,
        "reason": draft.reason,
        "snapshot": draft.snapshot or {},
        "created_at": iso(draft.created_at),
    }


def integration_out(integration: Integration | None) -> dict:
    if integration is None:
        return {
            "connected": False,
            "status": "disconnected",
            "auth_kind": None,
            "account_email": None,
            "last_error": None,
            "has_api_key": False,
            "api_key_preview": None,
        }
    details = integration.details or {}
    has_api_key = False
    api_key_preview = None
    if integration.secret_blob:
        try:
            secrets = decrypt_json(integration.secret_blob)
            key = secrets.get("api_key") or ""
            if key:
                has_api_key = True
                api_key_preview = f"••••{key[-4:]}" if len(key) >= 4 else "••••"
        except Exception:
            pass
    return {
        "connected": integration.status == "connected",
        "status": integration.status,
        "auth_kind": details.get("auth_kind"),
        "account_email": details.get("account_email"),
        "last_error": integration.last_error,
        "has_api_key": has_api_key,
        "api_key_preview": api_key_preview,
    }


def organization_out(org: BufferOrganization) -> dict:
    return {"id": org.id, "buffer_id": org.buffer_id, "name": org.name}


def channel_out(channel: BufferChannel) -> dict:
    return {
        "id": channel.id,
        "buffer_id": channel.buffer_id,
        "organization_id": channel.organization_id,
        "brand_id": channel.brand_id,
        "name": channel.name,
        "display_name": channel.display_name,
        "service": channel.service,
        "channel_type": channel.channel_type,
        "avatar": channel.avatar,
        "is_queue_paused": channel.is_queue_paused,
    }


def sync_out(record: BufferSyncRecord) -> dict:
    return {
        "id": record.id,
        "idea_id": record.idea_id,
        "action": record.action,
        "status": record.status,
        "buffer_id": record.buffer_id,
        "error": record.error,
        "created_at": iso(record.created_at),
        "updated_at": iso(record.updated_at),
    }


def gap_out(row: GapRecommendation, idea_title: str | None = None, opportunity_topic: str | None = None) -> dict:
    return {
        "id": row.id,
        "brand_id": row.brand_id,
        "channel_id": row.channel_id,
        "idea_id": row.idea_id,
        "idea_title": idea_title,
        "opportunity_id": row.opportunity_id,
        "opportunity_topic": opportunity_topic,
        "slot_at": iso(row.slot_at),
        "platform": row.platform,
        "reason": row.reason,
        "status": row.status,
    }


def voice_profile_out(profile: VoiceProfile) -> dict:
    return {
        "id": profile.id,
        "user_id": profile.user_id,
        "workspace_id": profile.workspace_id,
        "profile_description": profile.profile_description,
        "tone_characteristics": profile.tone_characteristics or {},
        "writing_patterns": profile.writing_patterns or {},
        "vocabulary_preferences": profile.vocabulary_preferences or {},
        "sample_references": list(profile.sample_references or []),
        "sample_count": profile.sample_count,
        "confidence_level": profile.confidence_level,
        "profile_version": profile.profile_version,
        "created_at": iso(profile.created_at),
        "updated_at": iso(profile.updated_at),
    }


def repurposed_variant_out(variant: RepurposedVariant) -> dict:
    generated = clean_ready_to_post(variant.generated_content)
    edited = clean_ready_to_post(variant.edited_content) if variant.edited_content is not None else None
    effective = edited if edited is not None else generated
    thread_posts = [clean_ready_to_post(post) for post in (variant.thread_posts or [])]
    return {
        "id": variant.id,
        "session_id": variant.session_id,
        "platform": variant.platform,
        "channel_id": variant.channel_id,
        "generated_content": generated,
        "edited_content": edited,
        "effective_content": effective,
        "character_count": len(effective or ""),
        "thread_posts": thread_posts,
        "evaluation": variant.evaluation or {},
        "tone_override": variant.tone_override,
        "version": variant.version,
        "approval_status": variant.approval_status,
        "approved_at": iso(variant.approved_at),
        "buffer_submission_id": variant.buffer_submission_id,
        "submission_status": variant.submission_status,
        "submission_error": variant.submission_error,
        "created_at": iso(variant.created_at),
        "updated_at": iso(variant.updated_at),
    }


def repurpose_session_out(session: RepurposeSession) -> dict:
    return {
        "id": session.id,
        "user_id": session.user_id,
        "workspace_id": session.workspace_id,
        "source_type": session.source_type,
        "source_buffer_post_id": session.source_buffer_post_id,
        "source_channel_id": session.source_channel_id,
        "source_platform": session.source_platform,
        "source_channel_name": session.source_channel_name,
        "source_published_at": iso(session.source_published_at),
        "original_content": session.original_content,
        "source_media": list(session.source_media or []),
        "source_engagement": session.source_engagement,
        "selected_platforms": list(session.selected_platforms or []),
        "analysis": session.analysis or {},
        "status": session.status,
        "error": session.error,
        "variants": [repurposed_variant_out(v) for v in session.variants],
        "created_at": iso(session.created_at),
        "updated_at": iso(session.updated_at),
    }
