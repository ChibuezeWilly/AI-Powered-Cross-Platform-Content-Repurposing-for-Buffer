"""Staged research pipeline. Each stage commits so a failed run can resume."""

import logging
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.ai.llm import complete_json
from app.database import SessionLocal
from app.models import (
    AudienceSignal,
    BrandProfile,
    ContentOpportunity,
    OpportunitySource,
    ResearchReport,
    ResearchRun,
    ResearchSource,
    ResearchStageRecord,
    SearchQueryRecord,
    utcnow,
)
from app.runtime import runtime
from app.sources.hn import collect_hn
from app.sources.rss import collect_rss
from app.sources.types import SourceItem
from app.sources.web import collect_web, enrich_excerpt
from app.sources.youtube import collect_youtube
from app.textutil import domain_of, jaccard, normalize_url, tokenize

logger = logging.getLogger("contentradar.research")

STAGE_PROGRESS = {
    "planner": 15,
    "collector": 40,
    "processor": 55,
    "analyzer": 75,
    "strategist": 88,
    "synthesizer": 100,
}


def load_context(db: Session, brand_id: str) -> dict:
    brand = db.get(BrandProfile, brand_id)
    if brand is None:
        raise RuntimeError("Brand no longer exists")
    audience = brand.audience
    voice = brand.voice
    prefs = brand.preferences
    return {
        "brand": brand,
        "name": brand.name,
        "industry": brand.industry,
        "description": brand.business_description,
        "product": brand.product_description,
        "audience": ", ".join(
            item.strip()
            for item in (audience.target_audience or "").replace("\r", "\n").replace(",", "\n").split("\n")
            if item.strip()
        ) if audience else "",
        "problems": audience.problems if audience else "",
        "questions": audience.questions if audience else "",
        "pillars": [{"id": pillar.id, "name": pillar.name, "description": pillar.description} for pillar in brand.pillars],
        "topics": list(prefs.topics or []) if prefs else [],
        "avoid": list(prefs.topics_to_avoid or []) if prefs else [],
        "goals": list(prefs.goals or []) if prefs else [],
        "platforms": list(prefs.platforms or []) if prefs else [],
        "tones": list(voice.tones or []) if voice else [],
        "window_hours": prefs.time_window_hours if prefs else 72,
        "rss": list(prefs.rss_feeds or []) if prefs else [],
        "hn": bool(prefs.enable_hacker_news) if prefs else True,
    }


def plan_queries(db: Session, run: ResearchRun, ctx: dict) -> list[dict]:
    focus = [topic.strip() for topic in (run.config or {}).get("focus_topics") or [] if topic.strip()]
    subjects = focus or ctx["topics"] or [pillar["name"] for pillar in ctx["pillars"]]
    subjects = subjects[:6]
    prior_rows = (
        db.query(SearchQueryRecord.query)
        .join(ResearchRun, ResearchRun.id == SearchQueryRecord.run_id)
        .filter(ResearchRun.brand_id == run.brand_id, ResearchRun.id != run.id)
        .all()
    )
    prior = {row[0].casefold() for row in prior_rows}
    drafts: list[dict] = []
    for subject in subjects:
        drafts.append({"query": f"{subject} {ctx['industry']}".strip(), "rationale": f"Recent coverage of {subject} in {ctx['industry'] or 'the brand industry'}."})
        drafts.append({"query": f"{subject} {ctx['audience']}".strip(), "rationale": f"Discussions that connect {subject} to the target audience."})
    llm = complete_json(
        "You plan web search queries for a content researcher. Return JSON {\"queries\": [{\"query\": \"\", \"rationale\": \"\"}]}. "
        "Use only the brand context. Do not claim results exist. Maximum 6 queries.",
        json_context(ctx, subjects),
        "research planning",
    )
    _add_usage(run, llm.usage)
    if llm.note:
        _limit(run, "llm", llm.note)
    if llm.data and isinstance(llm.data.get("queries"), list):
        drafted = []
        for item in llm.data["queries"]:
            if isinstance(item, dict) and str(item.get("query") or "").strip():
                drafted.append({"query": str(item["query"]).strip()[:240], "rationale": str(item.get("rationale") or "Model-suggested query.")[:500]})
        if drafted:
            drafts = drafted
    selected: list[dict] = []
    seen: set[str] = set()
    for item in drafts:
        key = item["query"].casefold()
        if key in prior or key in seen:
            continue
        seen.add(key)
        selected.append(item)
        if len(selected) == 6:
            break
    if not selected:
        for subject in subjects:
            candidate = f"{subject} update {utcnow().year}"
            if candidate.casefold() not in prior:
                selected.append({"query": candidate, "rationale": "Previous queries were repeated, so this run uses a broader follow-up."})
    return selected[:6]


def json_context(ctx: dict, subjects: list[str]) -> str:
    import json

    safe = {
        "brand": ctx["name"],
        "industry": ctx["industry"],
        "audience": ctx["audience"],
        "pillars": [pillar["name"] for pillar in ctx["pillars"]],
        "topics": subjects,
        "avoid": ctx["avoid"],
        "goals": ctx["goals"],
    }
    return json.dumps(safe)


def dedupe_items(items: list[SourceItem]) -> list[SourceItem]:
    kept: list[SourceItem] = []
    for item in items:
        norm = normalize_url(item.url)
        duplicate_at = None
        for index, existing in enumerate(kept):
            if normalize_url(existing.url) == norm or jaccard(existing.title, item.title) >= 0.82:
                duplicate_at = index
                break
        if duplicate_at is None:
            kept.append(item)
            continue
        current = kept[duplicate_at]
        current_rank = (current.published_at is not None, len(current.excerpt))
        candidate_rank = (item.published_at is not None, len(item.excerpt))
        if candidate_rank > current_rank:
            kept[duplicate_at] = item
    return kept


def within_window(item: SourceItem, start: datetime) -> bool:
    if item.published_at is None:
        return True
    published = item.published_at
    if published.tzinfo is None:
        published = published.replace(tzinfo=timezone.utc)
    return published >= start


def score_text(text: str, ctx: dict, published_at: datetime | None, source_type: str, window_start: datetime) -> dict:
    lowered = text.lower()
    avoid_hits = [term for term in ctx["avoid"] if term and term.lower() in lowered]
    pillar_hits = []
    for pillar in ctx["pillars"]:
        name = pillar["name"].lower()
        tokens = [token for token in tokenize(name) if len(token) > 3]
        if name and name in lowered or (tokens and all(token in lowered for token in tokens)):
            pillar_hits.append(pillar["name"])
    topic_hits = [topic for topic in ctx["topics"] if topic and topic.lower() in lowered]
    problem_hits = [token for token in tokenize(ctx["problems"]) if len(token) > 4 and token in lowered]
    brand_relevance = 0.15
    if pillar_hits:
        brand_relevance = min(1.0, 0.45 + 0.2 * len(pillar_hits))
    elif topic_hits:
        brand_relevance = 0.55
    elif ctx["industry"] and ctx["industry"].lower() in lowered:
        brand_relevance = 0.35
    if avoid_hits:
        brand_relevance = max(0.0, brand_relevance - 0.5)
    audience_relevance = 0.2
    if problem_hits:
        audience_relevance = min(1.0, 0.4 + 0.15 * len(problem_hits[:4]))
    elif ctx["audience"] and any(token in lowered for token in tokenize(ctx["audience"]) if len(token) > 4):
        audience_relevance = 0.6
    if published_at is None:
        recency = 0.25
        recency_reason = "Publication date is unknown, so recency is not assumed."
    else:
        published = published_at if published_at.tzinfo else published_at.replace(tzinfo=timezone.utc)
        age_hours = max(0.0, (datetime.now(timezone.utc) - published).total_seconds() / 3600)
        window = max(1.0, (datetime.now(timezone.utc) - window_start).total_seconds() / 3600)
        recency = max(0.15, 1 - (age_hours / window))
        recency_reason = f"Published {int(age_hours)} hours before retrieval. The configured window is {int(window)} hours."
    interest = {"discussion": 0.75, "video": 0.6, "rss": 0.55, "web": 0.5}.get(source_type, 0.45)
    interest_reason = (
        f"Source type is {source_type}. This is a heuristic about discussion vs. announcement formats, not a measure of audience demand."
    )
    content_potential = 0.35 if len(text) < 80 else 0.7 if len(text) < 280 else 0.85
    pillar_alignment = min(1.0, len(pillar_hits) / 1.5) if pillar_hits else (0.4 if topic_hits else 0.1)
    evidence = 0.3
    evidence_bits = ["A URL is stored."]
    if published_at is not None:
        evidence += 0.3
        evidence_bits.append("A publication date is available.")
    else:
        evidence_bits.append("No publication date is available.")
    if len(text) > 40:
        evidence += 0.3
        evidence_bits.append("An excerpt or title is stored.")
    evidence = min(1.0, evidence)
    components = {
        "brand_relevance": {
            "value": round(brand_relevance, 2),
            "weight": 0.24,
            "reason": f"Matches pillars: {', '.join(pillar_hits)}." if pillar_hits else "No direct content-pillar phrase match in the source text.",
        },
        "audience_relevance": {
            "value": round(audience_relevance, 2),
            "weight": 0.16,
            "reason": "Overlaps audience-problem language from the brand profile." if problem_hits else "Limited overlap with the saved audience problems.",
        },
        "recency": {"value": round(recency, 2), "weight": 0.16, "reason": recency_reason},
        "audience_interest": {"value": interest, "weight": 0.1, "reason": interest_reason},
        "content_potential": {
            "value": content_potential,
            "weight": 0.12,
            "reason": "Based on how much usable excerpt text was retrieved, not on predicted engagement.",
        },
        "pillar_alignment": {
            "value": round(pillar_alignment, 2),
            "weight": 0.12,
            "reason": f"Aligned pillars: {', '.join(pillar_hits)}." if pillar_hits else "Not aligned to a saved pillar by phrase match.",
        },
        "evidence_quality": {"value": round(evidence, 2), "weight": 0.1, "reason": " ".join(evidence_bits)},
    }
    composite = sum(item["value"] * item["weight"] for item in components.values())
    return {
        "method": "Weighted heuristic from source text, dates, and the saved brand profile. It is not a prediction of reach or engagement.",
        "composite": round(composite, 2),
        "components": components,
        "pillar_hits": pillar_hits,
        "avoid_hits": avoid_hits,
    }


def _is_connection_error(exc: Exception | str) -> bool:
    if isinstance(exc, (httpx.ConnectError, httpx.TimeoutException, httpx.NetworkError, ConnectionError, TimeoutError, OSError)):
        return True
    msg = str(exc).lower()
    return any(
        token in msg
        for token in (
            "connecterror",
            "connectionerror",
            "timed out",
            "timeout",
            "unreachable",
            "name or service not known",
            "temporary failure in name resolution",
            "connection reset",
            "connection refused",
        )
    )


def _stage_start(db: Session, run: ResearchRun, stage_name: str, input_count: int = 0) -> ResearchStageRecord:
    rec = (
        db.query(ResearchStageRecord)
        .filter(ResearchStageRecord.run_id == run.id, ResearchStageRecord.stage_name == stage_name)
        .one_or_none()
    )
    if rec is None:
        rec = ResearchStageRecord(run_id=run.id, stage_name=stage_name)
        db.add(rec)
    else:
        rec.retry_count = (rec.retry_count or 0) + 1
    rec.status = "running"
    rec.input_count = input_count
    rec.error = None
    rec.started_at = utcnow()
    rec.finished_at = None
    db.commit()
    db.refresh(rec)
    return rec


def _stage_end(
    db: Session,
    rec: ResearchStageRecord,
    *,
    status: str = "completed",
    output_count: int = 0,
    rejected_count: int = 0,
    error: str | None = None,
) -> None:
    rec.status = status
    rec.output_count = output_count
    rec.rejected_count = rejected_count
    rec.error = error
    rec.finished_at = utcnow()
    db.commit()


def execute_run(run_id: str, raise_on_error: bool = False) -> None:
    db = SessionLocal()
    current_stage: ResearchStageRecord | None = None
    try:
        run = db.get(ResearchRun, run_id)
        if run is None or run.status in {"completed", "insufficient", "paused", "stopped"}:
            return
        if run.status == "failed" and not (run.config or {}).get("allow_retry"):
            return
        run.status = "running"
        run.error = None
        run.started_at = run.started_at or utcnow()
        db.commit()
        ctx = load_context(db, run.brand_id)
        window_hours = int((run.config or {}).get("time_window_hours") or ctx["window_hours"] or 72)
        window_start = utcnow() - timedelta(hours=window_hours)

        if "planner" not in (run.stages_completed or []):
            if _honor_run_control(db, run): return
            runtime.checkpoint("planner")
            current_stage = _stage_start(db, run, "planner")
            queries = plan_queries(db, run, ctx)
            for item in queries:
                db.add(SearchQueryRecord(run_id=run.id, query=item["query"], rationale=item["rationale"]))
            _stage_end(db, current_stage, status="completed", output_count=len(queries))
            _finish_stage(db, run, "planner")

        if "collector" not in (run.stages_completed or []):
            if _honor_run_control(db, run): return
            runtime.checkpoint("collector")
            queries = [row.query for row in db.query(SearchQueryRecord).filter(SearchQueryRecord.run_id == run.id)]
            current_stage = _stage_start(db, run, "collector", input_count=len(queries))
            items, limitations = _collect(ctx, queries, window_start)
            for note in limitations:
                _limit(run, note.get("source", "source"), note.get("message", "Source limitation"))
            if not items and limitations and all(_is_connection_error(note.get("message", "")) for note in limitations):
                _stage_end(db, current_stage, status="failed", error="Network connection error during collection.")
                run.status = "interrupted"
                run.error = "Search stopped due to a network connection error. It will automatically restart when the app comes back up."
                run.finished_at = utcnow()
                db.commit()
                return
            run.sources_discovered = len(items)
            run.sources_fetched = len(items)
            run.config = {**(run.config or {}), "pending_items": [item.model_dump(mode="json") for item in items]}
            flag_modified(run, "config")
            col_status = "partially_completed" if (items and limitations) else "completed"
            _stage_end(db, current_stage, status=col_status, output_count=len(items))
            _finish_stage(db, run, "collector")

        if "processor" not in (run.stages_completed or []):
            if _honor_run_control(db, run): return
            runtime.checkpoint("processor")
            raw = [SourceItem.model_validate(item) for item in (run.config or {}).get("pending_items") or []]
            current_stage = _stage_start(db, run, "processor", input_count=len(raw))
            kept = [item for item in dedupe_items(raw) if within_window(item, window_start)]
            dropped_dated = len(raw) - len([item for item in raw if within_window(item, window_start)])
            if dropped_dated:
                _limit(run, "window", f"{dropped_dated} dated items were outside the {window_hours}-hour window and were excluded. Undated items were kept and labeled.")
            stored_count = _store_sources(db, run, kept[:40])
            run.sources_processed = stored_count
            run.sources_rejected = max(0, len(raw) - stored_count)
            run.config = {key: value for key, value in (run.config or {}).items() if key != "pending_items"}
            flag_modified(run, "config")
            _stage_end(db, current_stage, status="completed", output_count=stored_count, rejected_count=run.sources_rejected)
            _finish_stage(db, run, "processor")

        if "analyzer" not in (run.stages_completed or []):
            if _honor_run_control(db, run): return
            runtime.checkpoint("analyzer")
            src_cnt = db.query(ResearchSource).filter(ResearchSource.run_id == run.id).count()
            current_stage = _stage_start(db, run, "analyzer", input_count=src_cnt)
            _analyze(db, run, ctx, window_start)
            sig_cnt = db.query(AudienceSignal).filter(AudienceSignal.run_id == run.id).count()
            opp_cnt = db.query(ContentOpportunity).filter(ContentOpportunity.run_id == run.id).count()
            run.insights_extracted = sig_cnt
            run.opportunities_generated = opp_cnt
            _stage_end(db, current_stage, status="completed", output_count=opp_cnt)
            _finish_stage(db, run, "analyzer")

        if "strategist" not in (run.stages_completed or []):
            if _honor_run_control(db, run): return
            runtime.checkpoint("strategist")
            opp_cnt = db.query(ContentOpportunity).filter(ContentOpportunity.run_id == run.id).count()
            current_stage = _stage_start(db, run, "strategist", input_count=opp_cnt)
            _strategize(db, run, ctx)
            _stage_end(db, current_stage, status="completed", output_count=opp_cnt)
            _finish_stage(db, run, "strategist")

        if "synthesizer" not in (run.stages_completed or []):
            if _honor_run_control(db, run): return
            runtime.checkpoint("synthesizer")
            current_stage = _stage_start(db, run, "synthesizer")
            _synthesize(db, run, ctx, window_hours)
            _stage_end(db, current_stage, status="completed", output_count=1)
            _finish_stage(db, run, "synthesizer")

        if _honor_run_control(db, run): return
        source_count = db.query(ResearchSource).filter(ResearchSource.run_id == run.id).count()
        run.status = "completed" if source_count else "insufficient"
        if not source_count:
            _limit(run, "research", "No eligible sources were collected. No opportunities were invented.")
        run.finished_at = utcnow()
        run.progress = 100
        db.commit()
        logger.info("research_completed run_id=%s status=%s sources=%s", run.id, run.status, source_count)
    except Exception as exc:
        db.rollback()
        if current_stage is not None:
            st = db.get(ResearchStageRecord, current_stage.id)
            if st is not None:
                st.status = "failed"
                st.error = str(exc)
                st.finished_at = utcnow()
        failed = db.get(ResearchRun, run_id)
        if failed is not None:
            failed.status = "interrupted" if _is_connection_error(exc) else "failed"
            failed.error = str(exc)
            failed.finished_at = utcnow()
            db.commit()
        logger.exception("research_failed run_id=%s", run_id)
        if raise_on_error:
            raise
    finally:
        db.close()


def _honor_run_control(db: Session, run: ResearchRun) -> bool:
    db.refresh(run)
    if run.status == "stopping":
        run.status = "stopped"
        run.finished_at = utcnow()
    elif run.status == "pausing":
        run.status = "paused"
    else:
        return run.status in {"paused", "stopped"}
    db.commit()
    return True


def _collect(ctx: dict, queries: list[str], window_start: datetime) -> tuple[list[SourceItem], list[dict]]:
    if runtime.collector_override:
        return runtime.collector_override(ctx, queries, window_start)
    items: list[SourceItem] = []
    limitations: list[dict] = []
    if ctx["hn"]:
        hit = collect_hn(queries, window_start)
        items.extend(hit.items)
        limitations.extend(hit.limitations)
    else:
        limitations.append({"source": "hackernews", "message": "Hacker News is turned off for this brand."})
    if ctx["rss"]:
        hit = collect_rss(ctx["rss"])
        items.extend(hit.items)
        limitations.extend(hit.limitations)
    web = collect_web(queries)
    items.extend(web.items)
    limitations.extend(web.limitations)
    youtube = collect_youtube(queries)
    # YouTube is optional. A missing key is a limitation, not a failed run.
    if youtube.items or any(note.get("source") == "youtube" and "not configured" not in note.get("message", "") for note in youtube.limitations):
        items.extend(youtube.items)
    limitations.extend([note for note in youtube.limitations if "not configured" not in note.get("message", "")])
    if any(len(item.excerpt) < 80 for item in items[:8]):
        import httpx

        with httpx.Client(timeout=12, follow_redirects=True) as client:
            for item in items[:8]:
                enrich_excerpt(item, client)
    return items, limitations


def _store_sources(db: Session, run: ResearchRun, items: list[SourceItem]) -> int:
    stored = 0
    for item in items:
        try:
            db.add(
                ResearchSource(
                    run_id=run.id,
                    workspace_id=run.workspace_id,
                    brand_id=run.brand_id,
                    source_key=item.source_key[:200],
                    title=item.title,
                    url=item.url[:2000],
                    normalized_url=normalize_url(item.url)[:2000],
                    domain=(item.domain or domain_of(item.url))[:255],
                    published_at=item.published_at,
                    author=item.author[:300] if item.author else None,
                    excerpt=item.excerpt[:4000],
                    source_type=item.source_type[:32],
                    date_precision=item.date_precision[:16],
                    is_sample=item.is_sample,
                    fetch_status=item.fetch_status[:32],
                    extra=item.extra,
                )
            )
            stored += 1
        except Exception:  # noqa: BLE001
            continue
    return stored


def _analyze(db: Session, run: ResearchRun, ctx: dict, window_start: datetime) -> None:
    from app.services.missing_conversations import run_missing_conversation_analysis

    run_missing_conversation_analysis(db, run, ctx, window_start, score_text)


def _strategize(db: Session, run: ResearchRun, ctx: dict) -> None:
    opportunities = db.query(ContentOpportunity).filter(ContentOpportunity.run_id == run.id).all()
    for opportunity in opportunities:
        domains = sorted({source.domain for source in opportunity.sources if source.domain})
        domain = domains[0] if domains else "the source"
        opportunity.angles = [
            f"Explain what the source actually says, in plain language, for {ctx['audience'] or 'the audience'}.",
            f"Offer a founder opinion on how to respond, and mark every recommendation as an inference.",
            f"Turn one concrete detail from {domain} into a how-to. Do not add numbers that are not in the excerpt.",
        ]
        if "x" in (opportunity.platforms or []):
            opportunity.suggested_format = "x_thread" if opportunity.scores.get("composite", 0) >= 0.55 else "x_post"
        elif "linkedin" in (opportunity.platforms or []):
            opportunity.suggested_format = "educational"
        flag_modified(opportunity, "angles")


def _synthesize(db: Session, run: ResearchRun, ctx: dict, window_hours: int) -> None:
    opportunities = (
        db.query(ContentOpportunity).filter(ContentOpportunity.run_id == run.id).order_by(ContentOpportunity.research_date.desc()).all()
    )
    sources = db.query(ResearchSource).filter(ResearchSource.run_id == run.id).all()
    lines = [
        f"# Research report: {ctx['name']}",
        "",
        f"Window: the last {window_hours} hours where a publication date is known. Undated sources are included and marked unknown. They are not treated as breaking news.",
        "",
        "## Most actionable opportunities",
    ]
    if not opportunities:
        lines.append("No content opportunities cleared the evidence and relevance bar. Nothing was invented to fill this section.")
    for index, opportunity in enumerate(opportunities, start=1):
        score = int(round((opportunity.scores or {}).get("composite", 0) * 100))
        lines.append(f"### {index}. {opportunity.topic}")
        lines.append(f"Heuristic match: {score}/100. {opportunity.scores.get('method', '') if opportunity.scores else ''}")
        lines.append(opportunity.explanation)
        lines.append(opportunity.why_it_matters)
        lines.append("Sources: " + ", ".join(source.url for source in opportunity.sources))
        lines.append("")
    lines.append("## Sources")
    if not sources:
        lines.append("No sources were stored.")
    for source in sources:
        when = source.published_at.isoformat() if source.published_at else "Unknown date"
        sample = " [sample data]" if source.is_sample else ""
        lines.append(f"- {source.title} ({source.domain}, {when}, {source.source_type}){sample}: {source.url}")
    lines.append("")
    lines.append("## Limitations")
    notes = run.limitations or []
    if not notes:
        lines.append("- No adapter reported a limitation. Excerpts can still be incomplete.")
    for note in notes:
        lines.append(f"- {note.get('source', 'note')}: {note.get('message', '')}")
    lines.append("- Inferences are labeled. Statistics, quotes, and dates are included only when a stored source contains them.")
    report = ResearchReport(
        run_id=run.id,
        workspace_id=run.workspace_id,
        brand_id=run.brand_id,
        title=f"{ctx['name']} research",
        body="\n".join(lines),
        highlights=[opportunity.topic for opportunity in opportunities[:5]],
    )
    db.add(report)


def _finish_stage(db: Session, run: ResearchRun, stage: str) -> None:
    completed = list(run.stages_completed or [])
    if stage not in completed:
        completed.append(stage)
    run.stages_completed = completed
    run.stage = stage
    run.progress = STAGE_PROGRESS[stage]
    flag_modified(run, "stages_completed")
    flag_modified(run, "limitations")
    flag_modified(run, "token_usage")
    db.commit()
    db.refresh(run)


def _limit(run: ResearchRun, source: str, message: str) -> None:
    notes = list(run.limitations or [])
    notes.append({"source": source, "message": message})
    run.limitations = notes
    flag_modified(run, "limitations")


def _add_usage(run: ResearchRun, usage: dict) -> None:
    if not usage:
        return
    current = dict(run.token_usage or {})
    for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
        current[key] = int(current.get(key) or 0) + int(usage.get(key) or 0)
    run.token_usage = current
    flag_modified(run, "token_usage")
