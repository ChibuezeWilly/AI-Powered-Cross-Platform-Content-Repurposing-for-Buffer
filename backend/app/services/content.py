"""Turn one opportunity into several platform-aware ideas. Sources stay attached."""

import re

from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.ai.llm import complete_json
from app.models import BrandProfile, ContentDraft, ContentIdea, ContentOpportunity, ResearchSource, utcnow
from app.services.research import load_context
from app.textutil import clean_ready_to_post, contains_phrase, trim_text

PLATFORM_LIMITS = {
    "linkedin": 3000,
    "x": 280,
    "instagram": 2200,
    "facebook": 5000,
    "threads": 500,
    "tiktok": 2200,
    "youtube": 5000,
    "bluesky": 300,
    "mastodon": 500,
    "pinterest": 500,
}
HASHTAG_LIMITS = {"linkedin": 3, "x": 2, "instagram": 5, "facebook": 3, "threads": 2, "tiktok": 4, "bluesky": 2}

HOOKS = [
    "Here is a practical shift worth paying attention to right now:",
    "Most teams overlook this until it slows down execution:",
    "A clear takeaway from recent industry coverage:",
    "If you care about getting better results here, read this closely:",
]


def default_briefs(platforms: list[str]) -> list[dict]:
    briefs: list[dict] = []
    if "linkedin" in platforms:
        briefs.append({"format": "educational", "platform": "linkedin"})
    if "x" in platforms:
        briefs.append({"format": "x_thread", "platform": "x"})
    primary = platforms[0] if platforms else "linkedin"
    briefs.append({"format": "founder_story", "platform": primary})
    fillers = ("how_to", "opinion", "industry_commentary")
    index = 0
    while len(briefs) < 3:
        briefs.append({"format": fillers[index % len(fillers)], "platform": primary})
        index += 1
    return briefs[:3]


def generate_ideas(db: Session, opportunity: ContentOpportunity, briefs: list[dict] | None = None) -> list[ContentIdea]:
    ctx = load_context(db, opportunity.brand_id)
    chosen = briefs or default_briefs(ctx["platforms"])
    recent = (
        db.query(ContentIdea)
        .filter(ContentIdea.brand_id == opportunity.brand_id, ContentIdea.status == "approved")
        .order_by(ContentIdea.updated_at.desc())
        .limit(5)
        .all()
    )
    used_hooks = {idea.hook for idea in recent}
    created: list[ContentIdea] = []
    for offset, brief in enumerate(chosen):
        idea = _build_idea(db, opportunity, ctx, brief, variant=offset, used_hooks=used_hooks, recent=recent)
        db.add(idea)
        db.flush()
        _snapshot(db, idea, "generation")
        created.append(idea)
    db.commit()
    for idea in created:
        db.refresh(idea)
    return created


def regenerate_section(db: Session, idea: ContentIdea, section: str) -> ContentIdea:
    variant = int((idea.generation_meta or {}).get("variant") or 0) + 1
    ctx = load_context(db, idea.brand_id)
    sources = _sources_for(db, idea)
    opportunity = db.get(ContentOpportunity, idea.opportunity_id) if idea.opportunity_id else None
    topic = opportunity.topic if opportunity else idea.title
    fields = _fields(topic, ctx, sources, idea.format, idea.platform, variant, set())
    if section == "title":
        idea.title = fields["title"]
    elif section == "hook":
        idea.hook = fields["hook"]
    elif section == "talking_points":
        idea.talking_points = fields["talking_points"]
        flag_modified(idea, "talking_points")
    elif section == "cta":
        idea.cta = fields["cta"]
    elif section == "hashtags":
        idea.hashtags = fields["hashtags"]
        flag_modified(idea, "hashtags")
    elif section == "core_message":
        idea.core_message = fields["core_message"]
    elif section == "body":
        idea.body = clean_ready_to_post(_apply_voice(fields["body"], ctx))
    idea.generation_meta = {**(idea.generation_meta or {}), "variant": variant, "last_section": section}
    flag_modified(idea, "generation_meta")
    idea.updated_at = utcnow()
    _snapshot(db, idea, f"regenerate:{section}")
    db.commit()
    db.refresh(idea)
    return idea


def snapshot_edit(db: Session, idea: ContentIdea) -> None:
    _snapshot(db, idea, "edit")


def _build_idea(db, opportunity, ctx, brief, variant, used_hooks, recent) -> ContentIdea:
    platform = brief.get("platform") or (ctx["platforms"][0] if ctx["platforms"] else "linkedin")
    content_format = brief["format"]
    sources = list(opportunity.sources)
    fields = _fields(opportunity.topic, ctx, sources, content_format, platform, variant, used_hooks)
    llm_fields = _try_llm(opportunity, ctx, sources, content_format, platform, recent)
    if llm_fields:
        fields.update({key: value for key, value in llm_fields.items() if value})
        fields["body"] = llm_fields.get("body") or _render_body(fields, sources, content_format, platform)
        meta = {"provider": "llm", "variant": variant}
    else:
        meta = {"provider": "heuristic", "variant": variant, "note": "Draft assembled from stored excerpts. Inferences are labeled."}
    fields["body"] = _apply_voice(fields["body"], ctx)
    fields["body"] = clean_ready_to_post(fields["body"])
    fields["body"] = _fit(fields["body"], content_format, platform)
    return ContentIdea(
        workspace_id=opportunity.workspace_id,
        brand_id=opportunity.brand_id,
        opportunity_id=opportunity.id,
        pillar_id=opportunity.pillar_id,
        status="draft",
        title=fields["title"],
        core_message=fields["core_message"],
        target_audience=ctx["audience"],
        audience_problem=ctx["problems"] or "The problem named on the brand profile.",
        angle=fields["angle"],
        hook=fields["hook"],
        talking_points=fields["talking_points"],
        cta=fields["cta"],
        hashtags=fields["hashtags"],
        platform=platform,
        format=content_format,
        body=fields["body"],
        source_ids=[source.id for source in sources],
        generation_meta=meta,
    )


def _fields(topic, ctx, sources, content_format, platform, variant, used_hooks) -> dict:
    hook = HOOKS[variant % len(HOOKS)]
    spins = 0
    while hook in used_hooks and spins < len(HOOKS):
        variant += 1
        hook = HOOKS[variant % len(HOOKS)]
        spins += 1
    points = []
    for source in sources[:3]:
        excerpt = trim_text((source.excerpt or source.title).strip(), 180)
        if excerpt:
            points.append(excerpt)
    if not points:
        points.append(f"Key focus: {trim_text(topic, 160)}")
    angle = {
        "educational": "Break down the key insight in plain language.",
        "opinion": "Share a clear point of view backed by the source.",
        "founder_story": "Share a practical takeaway for peers and builders.",
        "how_to": "Give a short, actionable sequence of steps.",
        "industry_commentary": "Explain why this development matters now.",
        "x_thread": "Split the insight into a crisp, scannable thread.",
        "x_post": "Make one sharp observation.",
        "linkedin_post": "Write a clear professional post with a strong takeaway.",
        "instagram_caption": "Write a focused caption that stands on its own.",
        "facebook_post": "Write a straightforward, engaging post.",
    }.get(content_format, "Share a clear takeaway from the source.")
    title_prefix = {
        "founder_story": "Founder takeaway",
        "how_to": "How-to",
        "opinion": "Perspective",
        "x_thread": "Thread",
        "educational": "Breakdown",
    }.get(content_format, "Post")
    cta = "What are you seeing on your team? Share your perspective in the comments."
    hashtags = _hashtags(topic, ctx, platform)
    core = f"Why this matters for {ctx['audience'] or 'your audience'}: {trim_text(topic, 180)}"
    fields = {
        "title": trim_text(f"{title_prefix}: {topic}", 140),
        "hook": hook,
        "talking_points": points,
        "cta": cta,
        "hashtags": hashtags,
        "core_message": core,
        "angle": angle,
        "platform": platform,
        "format": content_format,
    }
    fields["body"] = _render_body(fields, sources, content_format, platform)
    return fields


def _hashtags(topic: str, ctx: dict, platform: str) -> list[str]:
    limit = HASHTAG_LIMITS.get(platform, 0)
    if limit == 0:
        return []
    tags = []
    for pillar in ctx["pillars"]:
        tag = re.sub(r"[^A-Za-z0-9]", "", pillar["name"].title())
        if tag and tag not in tags:
            tags.append(tag)
    for topic_name in ctx["topics"]:
        tag = re.sub(r"[^A-Za-z0-9]", "", topic_name.title())
        if tag and tag not in tags:
            tags.append(tag)
    return tags[:limit]


def _render_body(fields: dict, sources: list, content_format: str, platform: str) -> str:
    bullet_lines = "\n".join(f"• {point}" for point in fields["talking_points"])
    if content_format in {"x_thread"} or (platform == "x" and content_format == "opinion"):
        chunks = [fields["hook"], *fields["talking_points"], fields["cta"]]
        posts = []
        for chunk in chunks:
            posts.extend(_thread_chunks(chunk))
        return "\n\n".join(f"{index}/{len(posts)} {post}" for index, post in enumerate(posts, start=1))
    parts = [fields["hook"], bullet_lines, fields["core_message"], fields["cta"]]
    if fields["hashtags"] and platform != "x":
        parts.append(" ".join(f"#{tag}" for tag in fields["hashtags"]))
    return "\n\n".join(part for part in parts if part)


def _thread_chunks(text: str) -> list[str]:
    words = text.split()
    if not words:
        return []
    chunks: list[str] = []
    current = ""
    for word in words:
        candidate = word if not current else f"{current} {word}"
        if len(candidate) <= 240:
            current = candidate
        else:
            if current:
                chunks.append(current)
            current = word[:240]
    if current:
        chunks.append(current)
    return chunks


def _fit(body: str, content_format: str, platform: str) -> str:
    if content_format == "x_thread" or (platform == "x" and "\n\n1/" in body):
        posts = []
        for post in body.split("\n\n"):
            match = re.match(r"^\d+/\d+\s+", post)
            prefix = match.group(0) if match else ""
            rest = post[len(prefix) :]
            posts.append(prefix + trim_text(rest, 280 - len(prefix)))
        return "\n\n".join(posts)
    limit = PLATFORM_LIMITS.get(platform, 3000)
    if platform == "x":
        limit = 280
    return trim_text(body, limit)


def _apply_voice(body: str, ctx: dict) -> str:
    voice = _voice(ctx)
    cleaned = body
    for phrase in voice.get("words_to_avoid") or []:
        if contains_phrase(cleaned, phrase):
            cleaned = re.sub(re.escape(phrase), "", cleaned, flags=re.IGNORECASE)
    return re.sub(r"[ ]{2,}", " ", cleaned).strip()


def _voice(ctx: dict) -> dict:
    brand: BrandProfile = ctx["brand"]
    voice = brand.voice
    return {
        "words_to_use": list(voice.words_to_use or []) if voice else [],
        "words_to_avoid": list(voice.words_to_avoid or []) if voice else [],
        "examples": list(voice.example_posts or []) if voice else [],
        "tones": list(voice.tones or []) if voice else [],
    }


def _try_llm(opportunity, ctx, sources, content_format, platform, recent) -> dict | None:
    import json

    voice = _voice(ctx)
    catalog = [
        {"id": source.id, "title": source.title, "excerpt": (source.excerpt or "")[:400]}
        for source in sources
    ]
    examples = voice["examples"][:2]
    prior = [{"title": idea.title, "hook": idea.hook} for idea in recent]
    system = (
        "Write one ready-to-publish social post based on the supplied opportunity and source excerpts. Return JSON with keys title, core_message, hook, "
        "talking_points, cta, hashtags, body, source_ids. Every factual statement must be supported by an excerpt. "
        "Keep the body strictly as the post copy: do not include source titles, source names, domains, dates, URLs, citations, a Sources section, "
        "inference labels, editorial notes, or instructions to the user. Put source IDs only in source_ids; the app displays sources separately after the draft. "
        "Do not state unsupported implications as facts. Never invent numbers or quotes. "
        "Do not copy the example posts; use them only as voice reference. "
        f"Platform {platform}, format {content_format}, character guidance {PLATFORM_LIMITS.get(platform, 3000)}."
    )
    user = json.dumps(
        {
            "topic": opportunity.topic,
            "brand": ctx["name"],
            "audience": ctx["audience"],
            "tones": voice["tones"],
            "words_to_use": voice["words_to_use"],
            "words_to_avoid": voice["words_to_avoid"],
            "example_posts_for_voice_only": examples,
            "do_not_repeat": prior,
            "sources": catalog,
        }
    )
    result = complete_json(system, user, "content generation")
    data = result.data or {}
    if not data:
        return None
    allowed_ids = {source.id for source in sources}
    cited = set(data.get("source_ids") or [])
    if not cited or not cited.issubset(allowed_ids):
        return None
    body = clean_ready_to_post(str(data.get("body") or ""))
    if not body:
        return None
    known_urls = {source.url for source in sources}
    for found in re.findall(r"https?://[^\s)]+", body):
        if found.rstrip(".,") not in known_urls:
            return None
    corpus = " ".join(f"{source.title} {source.excerpt}" for source in sources)
    for number in re.findall(r"\b\d[\d,\.]{2,}%?\b", body):
        if number not in corpus:
            return None
    hashtags = [re.sub(r"[^A-Za-z0-9]", "", str(tag)) for tag in (data.get("hashtags") or [])]
    hashtags = [tag for tag in hashtags if tag][: HASHTAG_LIMITS.get(platform, 3)]
    points = [str(point) for point in (data.get("talking_points") or [])][:5]
    return {
        "title": trim_text(str(data.get("title") or opportunity.topic), 140),
        "core_message": str(data.get("core_message") or ""),
        "hook": str(data.get("hook") or ""),
        "talking_points": points,
        "cta": str(data.get("cta") or ""),
        "hashtags": hashtags,
        "body": body,
    }


def _sources_for(db: Session, idea: ContentIdea) -> list[ResearchSource]:
    if not idea.source_ids:
        return []
    return db.query(ResearchSource).filter(ResearchSource.id.in_(idea.source_ids), ResearchSource.workspace_id == idea.workspace_id).all()


def _snapshot(db: Session, idea: ContentIdea, reason: str) -> None:
    db.add(
        ContentDraft(
            idea_id=idea.id,
            body=idea.body,
            reason=reason,
            snapshot={
                "title": idea.title,
                "hook": idea.hook,
                "body": idea.body,
                "cta": idea.cta,
                "talking_points": idea.talking_points,
            },
        )
    )


def load_context_words(ctx: dict) -> dict:
    return _voice(ctx)
