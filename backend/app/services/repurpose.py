"""AI-powered cross-platform content repurposing service."""

import logging
import re
from datetime import datetime, timezone

from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.ai.llm import complete_json
from app.buffer.client import BufferAuthError, BufferError, BufferRateLimitError
from app.models import (
    BufferChannel,
    BufferOrganization,
    RepurposedVariant,
    RepurposeSession,
    VoiceProfile,
    new_id,
    utcnow,
)
from app.services.buffer_sync import (
    SyncExpired,
    _client,
    _expire,
    _require,
    refresh_tokens,
    scheduling_type_for,
)
from app.textutil import trim_text

logger = logging.getLogger("contentradar.repurpose")

SUPPORTED_PLATFORMS = ("linkedin", "x", "threads", "bluesky")
PLATFORM_LIMITS = {
    "linkedin": 3000,
    "x": 280,
    "threads": 500,
    "bluesky": 300,
}

AI_CLICHES = (
    "in today's fast-paced world",
    "game-changer",
    "game changer",
    "unlock the power",
    "delve into",
    "let's dive in",
    "buckle up",
    "here's the kicker",
    "tapestry",
    "revolutionize",
    "synergy",
)


def normalize_buffer_service(service: str) -> str:
    value = (service or "").strip().lower()
    if value in {"twitter", "x"}:
        return "x"
    return value


def _split_sentences(text: str) -> list[str]:
    parts = [part.strip() for part in re.split(r"(?<=[.!?])\s+|\n+", text.strip()) if part.strip()]
    return parts


def _extract_facts_and_claims(text: str) -> list[str]:
    facts: list[str] = []
    for sentence in _split_sentences(text):
        has_number = bool(re.search(r"\b\d+(?:[.,]\d+)?%?(?!\w)", sentence))
        has_proper = bool(re.search(r"(?<!^)\b[A-Z][a-zA-Z0-9_-]{2,}\b", sentence))
        if has_number or has_proper:
            facts.append(trim_text(sentence, 220))
    return facts[:8]


# ---------------------------------------------------------------------------
# Stage 1: Fetch Existing Content from Buffer
# ---------------------------------------------------------------------------


def fetch_buffer_posts(
    db: Session,
    workspace_id: str,
    *,
    statuses: list[str] | None = None,
    channel_id: str | None = None,
    platform: str | None = None,
    search: str = "",
    limit: int = 50,
) -> list[dict]:
    integration = _require(db, workspace_id)
    orgs = db.query(BufferOrganization).filter(BufferOrganization.workspace_id == workspace_id).all()
    channels = db.query(BufferChannel).filter(BufferChannel.workspace_id == workspace_id).all()
    channel_by_buffer_id = {ch.buffer_id: ch for ch in channels}

    def _run_fetch() -> list[dict]:
        collected: list[dict] = []
        with _client(integration) as client:
            for org in orgs:
                raw_posts = client.posts(org.buffer_id, statuses=statuses, limit=limit)
                for raw in raw_posts:
                    ch_buf_id = raw.get("channelId")
                    ch = channel_by_buffer_id.get(ch_buf_id) if ch_buf_id else None
                    ch_platform = normalize_buffer_service(ch.service) if ch else ""
                    text = (raw.get("text") or "").strip()
                    if not text:
                        continue
                    if channel_id and (ch is None or ch.id != channel_id):
                        continue
                    if platform and ch_platform != normalize_buffer_service(platform):
                        continue
                    if search and search.lower() not in text.lower():
                        continue
                    assets = raw.get("assets") or []
                    media = [
                        {
                            "id": a.get("id"),
                            "mime_type": a.get("mimeType"),
                            "source": a.get("source"),
                            "thumbnail": a.get("thumbnail"),
                        }
                        for a in assets
                        if isinstance(a, dict) and (a.get("source") or a.get("thumbnail"))
                    ]
                    engagement = raw.get("engagement") or raw.get("statistics")
                    if not isinstance(engagement, dict):
                        engagement = None
                    collected.append(
                        {
                            "id": str(raw.get("id")),
                            "text": text,
                            "status": raw.get("status") or "sent",
                            "channel_id": ch.id if ch else None,
                            "channel_buffer_id": ch_buf_id,
                            "channel_name": ch.display_name if ch else "Buffer channel",
                            "platform": ch_platform or "unknown",
                            "published_at": raw.get("sentAt") or raw.get("dueAt") or raw.get("createdAt"),
                            "media": media,
                            "engagement": engagement,
                        }
                    )
        return collected[:limit]

    try:
        return _run_fetch()
    except BufferAuthError as exc:
        if refresh_tokens(db, integration):
            db.refresh(integration)
            try:
                return _run_fetch()
            except BufferAuthError as exc2:
                _expire(db, integration, str(exc2))
                raise SyncExpired(str(exc2)) from exc2
        _expire(db, integration, str(exc))
        raise SyncExpired(str(exc)) from exc


# ---------------------------------------------------------------------------
# Stage 2: AI Content Analysis
# ---------------------------------------------------------------------------


def analyze_source_post(original_content: str, source_platform: str = "") -> dict:
    cleaned = original_content.strip()
    sentences = _split_sentences(cleaned)
    first_sentence = sentences[0] if sentences else trim_text(cleaned, 160)
    facts_and_claims = _extract_facts_and_claims(cleaned)

    system = (
        "You analyse a single social post to build a truthful structured brief before cross-platform repurposing. "
        "Return strict JSON with keys: main_topic (string), central_message (string), intended_audience (string), "
        "main_takeaway (string), supporting_points (list of strings), cta (string), writing_tone (string), "
        "content_structure (string), facts_and_claims (list of strings). "
        "NEVER invent statistics, quotes, names, or claims not explicitly present in the source text."
    )
    user = f"Source platform: {source_platform or 'unspecified'}\n\nOriginal post:\n{cleaned}"
    result = complete_json(system, user, "repurpose_analysis")
    data = result.data if result.data else {}

    supporting = [str(item).strip() for item in (data.get("supporting_points") or []) if str(item).strip()]
    if not supporting:
        supporting = [trim_text(s, 200) for s in sentences[1:5]] or [trim_text(first_sentence, 200)]

    llm_facts = [str(item).strip() for item in (data.get("facts_and_claims") or []) if str(item).strip()]
    verified_facts = llm_facts or facts_and_claims

    cta_guess = ""
    if sentences and ("?" in sentences[-1] or any(w in sentences[-1].lower() for w in ("comment", "share", "reply", "read", "try", "let me know", "what do you"))):
        cta_guess = sentences[-1]

    has_bullets = bool(re.search(r"(?m)^\s*[-*•\d+\.]\s+", cleaned))
    structure_guess = "hook + bulleted points" if has_bullets else ("multi-paragraph narrative" if "\n\n" in cleaned else "single-block post")

    return {
        "main_topic": str(data.get("main_topic") or trim_text(first_sentence, 120)).strip(),
        "central_message": str(data.get("central_message") or trim_text(first_sentence, 240)).strip(),
        "intended_audience": str(data.get("intended_audience") or "Practitioners and followers interested in this topic").strip(),
        "main_takeaway": str(data.get("main_takeaway") or trim_text(sentences[-1] if sentences else first_sentence, 220)).strip(),
        "supporting_points": supporting[:6],
        "cta": str(data.get("cta") or cta_guess).strip(),
        "writing_tone": str(data.get("writing_tone") or "conversational and direct").strip(),
        "content_structure": str(data.get("content_structure") or structure_guess).strip(),
        "facts_and_claims": verified_facts[:10],
        "analysis_note": result.note,
    }


# ---------------------------------------------------------------------------
# Stage 3: User Writing Voice Profile
# ---------------------------------------------------------------------------


def _compute_voice_metrics(samples: list[str]) -> dict:
    if not samples:
        return {
            "confidence_level": "insufficient",
            "profile_description": "No writing samples yet. Using a clear, natural baseline voice until samples are provided.",
            "tone_characteristics": {"primary_tone": "clear and conversational", "humor": "minimal"},
            "writing_patterns": {
                "sentence_length": "medium",
                "structure": "short paragraphs",
                "formatting_habits": "clean line breaks",
                "opening_patterns": "direct statement",
                "closing_patterns": "open question or takeaway",
                "emoji_usage": "minimal",
            },
            "vocabulary_preferences": {
                "vocabulary": "plain, accessible language",
                "common_expressions": [],
                "preferred_style": "direct and practical",
            },
        }

    all_text = "\n\n".join(samples)
    sentences = _split_sentences(all_text)
    avg_words = sum(len(s.split()) for s in sentences) / max(len(sentences), 1)
    length_label = "short and punchy" if avg_words < 12 else ("medium and balanced" if avg_words <= 20 else "detailed and analytical")
    emoji_count = len(re.findall(r"[\U0001F300-\U0001FAFF]", all_text))
    emoji_label = "none" if emoji_count == 0 else ("light" if emoji_count <= len(samples) * 2 else "frequent")
    questions = sum(1 for s in samples if "?" in s)
    bullets = sum(1 for s in samples if re.search(r"(?m)^\s*[-*•]\s+", s))
    confidence = "basic" if len(samples) < 3 else "established"

    system = (
        "Analyze the user's writing samples and return strict JSON describing their writing voice. "
        "Keys: profile_description (string), tone_characteristics (object with primary_tone, personality, humor), "
        "writing_patterns (object with sentence_length, structure, formatting_habits, opening_patterns, closing_patterns, emoji_usage), "
        "vocabulary_preferences (object with vocabulary, common_expressions (list), preferred_style). "
        "If samples are fewer than 3, explicitly note limited sample size rather than overclaiming."
    )
    user = f"Sample count: {len(samples)}\n\nSamples:\n" + "\n---\n".join(trim_text(s, 600) for s in samples[:10])
    llm = complete_json(system, user, "voice_profile")
    data = llm.data or {}

    default_desc = (
        f"Preliminary voice profile built from {len(samples)} sample(s) ({length_label} sentences, {emoji_label} emoji usage)."
        if confidence == "basic"
        else f"Established voice profile built from {len(samples)} samples ({length_label} sentences, {emoji_label} emoji usage)."
    )

    return {
        "confidence_level": confidence,
        "profile_description": str(data.get("profile_description") or default_desc),
        "tone_characteristics": data.get("tone_characteristics")
        if isinstance(data.get("tone_characteristics"), dict)
        else {"primary_tone": "conversational and practical", "personality": "direct", "humor": "subtle"},
        "writing_patterns": data.get("writing_patterns")
        if isinstance(data.get("writing_patterns"), dict)
        else {
            "sentence_length": length_label,
            "structure": "bulleted points and short paragraphs" if bullets else "short paragraphs",
            "formatting_habits": "uses line breaks for readability",
            "opening_patterns": "hook or observation",
            "closing_patterns": "question to invite discussion" if questions else "concise takeaway",
            "emoji_usage": emoji_label,
        },
        "vocabulary_preferences": data.get("vocabulary_preferences")
        if isinstance(data.get("vocabulary_preferences"), dict)
        else {
            "vocabulary": "clear and concrete",
            "common_expressions": [],
            "preferred_style": "practical, non-jargon",
        },
    }


def get_or_build_voice_profile(db: Session, workspace_id: str, user_id: str) -> VoiceProfile:
    profile = (
        db.query(VoiceProfile)
        .filter(VoiceProfile.workspace_id == workspace_id, VoiceProfile.user_id == user_id)
        .one_or_none()
    )
    if profile is not None:
        return profile
    return rebuild_voice_profile(db, workspace_id, user_id, samples=[], use_buffer_history=True)


def rebuild_voice_profile(
    db: Session,
    workspace_id: str,
    user_id: str,
    *,
    samples: list[str],
    use_buffer_history: bool = True,
) -> VoiceProfile:
    collected = [s.strip() for s in samples if s and s.strip()]
    if use_buffer_history:
        try:
            history = fetch_buffer_posts(db, workspace_id, statuses=["sent"], limit=15)
            for item in history:
                if item.get("text") and item["text"] not in collected:
                    collected.append(item["text"])
        except (SyncExpired, BufferError):
            pass

    metrics = _compute_voice_metrics(collected)
    profile = (
        db.query(VoiceProfile)
        .filter(VoiceProfile.workspace_id == workspace_id, VoiceProfile.user_id == user_id)
        .one_or_none()
    )
    if profile is None:
        profile = VoiceProfile(workspace_id=workspace_id, user_id=user_id, profile_version=1)
        db.add(profile)
    else:
        profile.profile_version = (profile.profile_version or 1) + 1

    profile.profile_description = metrics["profile_description"]
    profile.tone_characteristics = metrics["tone_characteristics"]
    profile.writing_patterns = metrics["writing_patterns"]
    profile.vocabulary_preferences = metrics["vocabulary_preferences"]
    profile.sample_references = [trim_text(s, 300) for s in collected[:10]]
    profile.sample_count = len(collected)
    profile.confidence_level = metrics["confidence_level"]
    profile.updated_at = utcnow()
    db.commit()
    db.refresh(profile)
    return profile


def update_voice_profile(db: Session, profile: VoiceProfile, patch: dict) -> VoiceProfile:
    for field in ("profile_description", "tone_characteristics", "writing_patterns", "vocabulary_preferences", "sample_references"):
        if field in patch and patch[field] is not None:
            setattr(profile, field, patch[field])
            if field != "profile_description":
                flag_modified(profile, field)
    if "sample_references" in patch and patch["sample_references"] is not None:
        profile.sample_count = len(profile.sample_references)
        profile.confidence_level = "insufficient" if profile.sample_count == 0 else ("basic" if profile.sample_count < 3 else "established")
    profile.profile_version = (profile.profile_version or 1) + 1
    profile.updated_at = utcnow()
    db.commit()
    db.refresh(profile)
    return profile


# ---------------------------------------------------------------------------
# Stage 4: Cross-Platform Content Generation
# ---------------------------------------------------------------------------


def _platform_guidelines(platform: str) -> str:
    if platform == "linkedin":
        return "LinkedIn: professional but conversational, strong opening hook, readable paragraph spacing, meaningful insight, appropriate CTA, max 3 hashtags, <= 3000 chars."
    if platform == "x":
        return "X: concise and direct, strong opening, focused message. Each post MUST be <= 280 chars. If the topic needs more detail, return a multi-post thread in thread_posts (each <= 280 chars)."
    if platform == "threads":
        return "Threads: conversational and engaging, natural language, clean short paragraphs, avoid formal corporate tone, <= 500 chars."
    return "Bluesky: concise and conversational, preserve the main insight, <= 300 chars."


def _fallback_generate_platform(
    platform: str,
    original_content: str,
    analysis: dict,
    voice: VoiceProfile,
    tone_override: str | None = None,
) -> tuple[str, list[str]]:
    central = analysis.get("central_message") or trim_text(original_content, 200)
    points = analysis.get("supporting_points") or []
    takeaway = analysis.get("main_takeaway") or ""
    cta = analysis.get("cta") or "What are you seeing in your own work?"
    tone_prefix = f"[{tone_override}] " if tone_override else ""

    if platform == "linkedin":
        bullets = "\n".join(f"• {p}" for p in points[:3])
        parts = [f"{tone_prefix}{central}"]
        if bullets:
            parts.append(bullets)
        if takeaway and takeaway != central:
            parts.append(takeaway)
        if cta:
            parts.append(cta)
        text = trim_text("\n\n".join(parts), PLATFORM_LIMITS["linkedin"])
        return text, []

    if platform == "x":
        lead = trim_text(f"{tone_prefix}{central}", 270)
        if len(points) >= 2:
            thread = [lead]
            for idx, pt in enumerate(points[:3], start=2):
                thread.append(trim_text(f"{idx}/ {pt}", 275))
            if takeaway and takeaway != central:
                thread.append(trim_text(f"{len(thread) + 1}/ {takeaway}", 275))
            return thread[0], thread
        return lead, []

    if platform == "threads":
        second = points[0] if points else takeaway
        body = f"{tone_prefix}{central}" + (f"\n\n{second}" if second and second != central else "")
        if cta:
            body += f"\n\n{cta}"
        return trim_text(body, PLATFORM_LIMITS["threads"]), []

    # bluesky
    insight = takeaway if takeaway and len(takeaway) < len(central) else central
    return trim_text(f"{tone_prefix}{insight}", PLATFORM_LIMITS["bluesky"]), []


def _generate_one_variant(
    platform: str,
    original_content: str,
    analysis: dict,
    voice: VoiceProfile,
    tone_override: str | None = None,
    approach: str | None = None,
) -> tuple[str, list[str]]:
    limit = PLATFORM_LIMITS[platform]
    system = (
        f"Adapt the analysed post into a native {platform} post. "
        f"{_platform_guidelines(platform)} "
        "Preserve the author's intent and voice. Do NOT invent statistics, names, or claims not in the analysis. "
        "Return strict JSON with keys: content (string), thread_posts (list of strings, only populated for X threads when needed)."
    )
    voice_summary = {
        "confidence": voice.confidence_level,
        "description": voice.profile_description,
        "tone": voice.tone_characteristics,
        "patterns": voice.writing_patterns,
        "vocabulary": voice.vocabulary_preferences,
    }
    user = (
        f"Platform: {platform} (max {limit} chars)\n"
        f"Tone override: {tone_override or 'none'}\n"
        f"Approach: {approach or 'platform-native adaptation'}\n"
        f"Voice profile: {voice_summary}\n"
        f"Source analysis: {analysis}\n"
        f"Original post: {trim_text(original_content, 1500)}"
    )
    res = complete_json(system, user, f"repurpose_{platform}")
    data = res.data or {}
    content = str(data.get("content") or "").strip()
    thread_posts = [trim_text(str(p).strip(), PLATFORM_LIMITS["x"]) for p in (data.get("thread_posts") or []) if str(p).strip()]
    if not content:
        return _fallback_generate_platform(platform, original_content, analysis, voice, tone_override=tone_override)
    if platform == "x" and thread_posts:
        content = trim_text(thread_posts[0], PLATFORM_LIMITS["x"])
    else:
        content = trim_text(content, limit)
    return content, thread_posts


# ---------------------------------------------------------------------------
# Stage 5: Content Quality Evaluation
# ---------------------------------------------------------------------------


def evaluate_variant(
    platform: str,
    content: str,
    thread_posts: list[str],
    original_content: str,
    analysis: dict,
    voice: VoiceProfile,
) -> dict:
    limit = PLATFORM_LIMITS[platform]
    effective_posts = thread_posts if (platform == "x" and thread_posts) else [content]
    over_limit = any(len(p) > limit for p in effective_posts)
    lowered = content.lower()
    cliches = [c for c in AI_CLICHES if c in lowered]

    source_numbers = set(re.findall(r"\b\d+(?:[.,]\d+)?%?(?!\w)", original_content))
    generated_numbers = set(re.findall(r"\b\d+(?:[.,]\d+)?%?(?!\w)", "\n".join(effective_posts)))
    # Allow thread index numbers like 1/, 2/ when thread_posts is used
    thread_indices = {str(i) for i in range(1, len(effective_posts) + 2)}
    unsupported_numbers = sorted(generated_numbers - source_numbers - thread_indices)

    first_line = content.splitlines()[0].strip() if content.strip() else ""
    hook_ok = 12 <= len(first_line) <= 180
    avg_line = len(content) / max(len([ln for ln in content.splitlines() if ln.strip()]), 1)
    readable = avg_line <= 320 and not over_limit

    suggestions: list[str] = []
    if over_limit:
        suggestions.append(f"Trim text to stay within {platform}'s {limit}-character limit.")
    if cliches:
        suggestions.append(f"Replace generic AI phrasing ({', '.join(cliches[:2])}) with direct language.")
    if unsupported_numbers:
        suggestions.append(f"Verify numbers not found in the source post: {', '.join(unsupported_numbers)}.")
    if not hook_ok:
        suggestions.append("Strengthen the opening line so the hook stands on its own.")
    if platform == "linkedin" and "\n\n" not in content and len(content) > 220:
        suggestions.append("Add paragraph breaks for LinkedIn readability.")

    return {
        "dimensions": {
            "voice_consistency": "basic_baseline" if voice.confidence_level == "insufficient" else "aligned",
            "message_preservation": "preserved" if analysis.get("main_topic") else "check_message",
            "platform_fit": "needs_attention" if over_limit else "good",
            "hook_strength": "good" if hook_ok else "needs_attention",
            "readability": "good" if readable else "needs_attention",
            "generic_language": "cliches_detected" if cliches else "clean",
            "factual_consistency": "unsupported_numbers_flagged" if unsupported_numbers else "consistent",
        },
        "cliches_found": cliches,
        "unsupported_numbers": unsupported_numbers,
        "within_character_limit": not over_limit,
        "character_limit": limit,
        "suggestions": suggestions,
        "note": "Qualitative editorial checks to assist your review (not a performance prediction).",
    }


# ---------------------------------------------------------------------------
# Stage 6 & 7: Session Lifecycle, Review, Approval & Buffer Distribution
# ---------------------------------------------------------------------------


def _default_channel_for_platform(db: Session, workspace_id: str, platform: str) -> str | None:
    channels = db.query(BufferChannel).filter(BufferChannel.workspace_id == workspace_id).all()
    for ch in channels:
        if normalize_buffer_service(ch.service) == platform:
            return ch.id
    return None


def create_repurpose_session(
    db: Session,
    *,
    workspace_id: str,
    user_id: str,
    payload: dict,
) -> RepurposeSession:
    platforms = [p for p in payload["selected_platforms"] if p in SUPPORTED_PLATFORMS]
    if not platforms:
        raise BufferError("Select at least one supported platform (linkedin, x, threads, bluesky).")

    session = RepurposeSession(
        workspace_id=workspace_id,
        user_id=user_id,
        source_type=payload.get("source_type") or "buffer",
        source_buffer_post_id=payload.get("source_buffer_post_id"),
        source_channel_id=payload.get("source_channel_id"),
        source_platform=payload.get("source_platform") or "",
        source_channel_name=payload.get("source_channel_name") or "",
        source_published_at=payload.get("source_published_at"),
        original_content=payload["original_content"].strip(),
        source_media=payload.get("source_media") or [],
        source_engagement=payload.get("source_engagement"),
        selected_platforms=platforms,
        status="analyzing",
    )
    db.add(session)
    db.flush()

    session.analysis = analyze_source_post(session.original_content, session.source_platform)
    session.status = "analyzed"
    db.commit()
    db.refresh(session)
    return session


def generate_variants_for_session(
    db: Session,
    session: RepurposeSession,
    *,
    platforms: list[str] | None = None,
) -> RepurposeSession:
    chosen = [p for p in (platforms or session.selected_platforms) if p in SUPPORTED_PLATFORMS]
    if not chosen:
        raise BufferError("Select at least one supported platform.")
    session.selected_platforms = chosen
    session.status = "generating"
    db.commit()

    voice = get_or_build_voice_profile(db, session.workspace_id, session.user_id)
    existing_by_platform = {v.platform: v for v in session.variants}

    for platform in chosen:
        existing = existing_by_platform.get(platform)
        # Preserve manual edits if variant was already manually edited
        if existing is not None and existing.edited_content is not None:
            continue
        content, thread_posts = _generate_one_variant(
            platform,
            session.original_content,
            session.analysis or {},
            voice,
        )
        evaluation = evaluate_variant(platform, content, thread_posts, session.original_content, session.analysis or {}, voice)
        if existing is None:
            variant = RepurposedVariant(
                session_id=session.id,
                workspace_id=session.workspace_id,
                platform=platform,
                channel_id=_default_channel_for_platform(db, session.workspace_id, platform),
                generated_content=content,
                thread_posts=thread_posts,
                evaluation=evaluation,
                idempotency_key=f"{session.id}:{platform}:{new_id()[:8]}",
            )
            db.add(variant)
        else:
            existing.generated_content = content
            existing.thread_posts = thread_posts
            existing.evaluation = evaluation
            existing.version = (existing.version or 1) + 1
            existing.approval_status = "pending"
            existing.updated_at = utcnow()

    session.status = "in_review"
    session.updated_at = utcnow()
    db.commit()
    db.refresh(session)
    return session


def regenerate_single_variant(
    db: Session,
    session: RepurposeSession,
    variant: RepurposedVariant,
    *,
    tone_override: str | None = None,
    approach: str | None = None,
) -> RepurposedVariant:
    voice = get_or_build_voice_profile(db, session.workspace_id, session.user_id)
    content, thread_posts = _generate_one_variant(
        variant.platform,
        session.original_content,
        session.analysis or {},
        voice,
        tone_override=tone_override,
        approach=approach,
    )
    variant.generated_content = content
    variant.edited_content = None
    variant.thread_posts = thread_posts
    variant.tone_override = tone_override
    variant.version = (variant.version or 1) + 1
    variant.approval_status = "pending"
    variant.approved_at = None
    variant.evaluation = evaluate_variant(
        variant.platform,
        content,
        thread_posts,
        session.original_content,
        session.analysis or {},
        voice,
    )
    variant.updated_at = utcnow()
    db.commit()
    db.refresh(variant)
    return variant


def edit_variant(
    db: Session,
    session: RepurposeSession,
    variant: RepurposedVariant,
    *,
    content: str,
    thread_posts: list[str] | None = None,
    channel_id: str | None = None,
) -> RepurposedVariant:
    voice = get_or_build_voice_profile(db, session.workspace_id, session.user_id)
    variant.edited_content = content
    if thread_posts is not None:
        variant.thread_posts = thread_posts
    if channel_id is not None:
        variant.channel_id = channel_id or None
    variant.evaluation = evaluate_variant(
        variant.platform,
        content,
        variant.thread_posts or [],
        session.original_content,
        session.analysis or {},
        voice,
    )
    variant.updated_at = utcnow()
    db.commit()
    db.refresh(variant)
    return variant


def set_variant_approval(db: Session, session: RepurposeSession, variant: RepurposedVariant, user_id: str, approved: bool) -> RepurposedVariant:
    variant.approval_status = "approved" if approved else "pending"
    variant.approved_at = utcnow() if approved else None
    variant.approved_by = user_id if approved else None
    variant.updated_at = utcnow()
    if any(v.approval_status == "approved" for v in session.variants):
        session.status = "approved"
    else:
        session.status = "in_review"
    session.updated_at = utcnow()
    db.commit()
    db.refresh(variant)
    return variant


def bulk_approve_variants(db: Session, session: RepurposeSession, user_id: str) -> RepurposeSession:
    now = utcnow()
    for variant in session.variants:
        variant.approval_status = "approved"
        variant.approved_at = now
        variant.approved_by = user_id
        variant.updated_at = now
    if session.variants:
        session.status = "approved"
    session.updated_at = now
    db.commit()
    db.refresh(session)
    return session


def submit_variants_to_buffer(
    db: Session,
    session: RepurposeSession,
    *,
    variant_ids: list[str] | None = None,
    action: str = "schedule",
    confirm_schedule: bool = True,
    due_at: datetime | None = None,
    channel_overrides: dict[str, str] | None = None,
) -> RepurposeSession:
    if action == "schedule" and not confirm_schedule:
        raise BufferError("Confirm scheduling before sending posts to Buffer.")

    integration = _require(db, session.workspace_id)
    targets = [
        v for v in session.variants
        if (variant_ids is None or v.id in variant_ids)
    ]
    if not targets:
        raise BufferError("No variants selected for Buffer submission.")
    not_approved = [v.platform for v in targets if v.approval_status != "approved"]
    if not_approved:
        raise BufferError(f"Approve {', '.join(not_approved)} before sending to Buffer.")

    session.status = "submitting"
    db.commit()

    overrides = channel_overrides or {}
    mode = "customScheduled" if due_at else "addToQueue"
    save_draft = action == "draft"
    due_str = None
    if due_at:
        dt = due_at.replace(tzinfo=timezone.utc) if due_at.tzinfo is None else due_at.astimezone(timezone.utc)
        due_str = dt.strftime("%Y-%m-%dT%H:%M:%S.000Z")

    success_count = 0
    failure_count = 0

    for variant in targets:
        # Idempotency: never create duplicate Buffer posts for already-submitted variants
        if variant.submission_status in {"queued", "draft"} and variant.buffer_submission_id:
            success_count += 1
            continue

        ch_id = overrides.get(variant.id) or variant.channel_id or _default_channel_for_platform(db, session.workspace_id, variant.platform)
        channel = db.get(BufferChannel, ch_id) if ch_id else None
        if channel is None or channel.workspace_id != session.workspace_id:
            variant.submission_status = "failed"
            variant.submission_error = f"No connected Buffer channel found for {variant.platform}."
            failure_count += 1
            db.commit()
            continue

        if normalize_buffer_service(channel.service) != variant.platform:
            variant.submission_status = "failed"
            variant.submission_error = f"Channel {channel.display_name} ({channel.service}) does not match {variant.platform}."
            failure_count += 1
            db.commit()
            continue

        effective_text = (variant.edited_content if variant.edited_content is not None else variant.generated_content).strip()
        limit = PLATFORM_LIMITS[variant.platform]
        posts_to_send = variant.thread_posts if (variant.platform == "x" and variant.thread_posts) else [effective_text]
        if any(not p.strip() or len(p) > limit for p in posts_to_send):
            variant.submission_status = "failed"
            variant.submission_error = f"Content must be non-empty and <= {limit} characters for {variant.platform}."
            failure_count += 1
            db.commit()
            continue

        variant.channel_id = channel.id
        variant.submission_status = "submitting"
        variant.submission_error = None
        db.commit()

        schedule_type = scheduling_type_for(channel.service, channel.channel_type)

        def _send_with_client() -> dict:
            with _client(integration) as client:
                created_ids: list[str] = []
                last_post: dict = {}
                for part in posts_to_send:
                    last_post = client.create_post(
                        channel_id=channel.buffer_id,
                        text=part,
                        scheduling_type=schedule_type,
                        mode=mode,
                        save_to_draft=save_draft,
                        due_at=due_str,
                    )
                    if last_post.get("id"):
                        created_ids.append(str(last_post["id"]))
                return {"id": created_ids[0] if created_ids else None, "ids": created_ids, "post": last_post}

        try:
            res = _send_with_client()
        except BufferAuthError as exc:
            if refresh_tokens(db, integration):
                db.refresh(integration)
                try:
                    res = _send_with_client()
                except Exception as exc2:  # noqa: BLE001
                    _expire(db, integration, str(exc2))
                    variant.submission_status = "failed"
                    variant.submission_error = str(exc2)
                    failure_count += 1
                    db.commit()
                    continue
            else:
                _expire(db, integration, str(exc))
                variant.submission_status = "failed"
                variant.submission_error = str(exc)
                failure_count += 1
                db.commit()
                continue
        except (BufferRateLimitError, BufferError) as exc:
            variant.submission_status = "failed"
            variant.submission_error = str(exc)
            failure_count += 1
            db.commit()
            continue
        except Exception as exc:  # noqa: BLE001
            logger.warning("repurpose_submit_error variant_id=%s error=%s", variant.id, exc)
            variant.submission_status = "failed"
            variant.submission_error = f"Unexpected submission error: {exc}"
            failure_count += 1
            db.commit()
            continue

        variant.buffer_submission_id = res.get("id")
        variant.submission_status = "draft" if save_draft else "queued"
        variant.submission_response = res
        variant.submission_error = None
        variant.updated_at = utcnow()
        success_count += 1
        db.commit()

    if failure_count == 0:
        session.status = "completed"
    elif success_count > 0:
        session.status = "partial_failure"
    else:
        session.status = "failed"
    session.updated_at = utcnow()
    db.commit()
    db.refresh(session)
    return session
