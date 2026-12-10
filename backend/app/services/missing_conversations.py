"""The Missing Conversation engine: signals -> themes -> brand coverage comparison -> opportunities."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from app.models import (
    AudienceSignal,
    BrandContentItem,
    ContentOpportunity,
    ConversationTheme,
    FirstPartySource,
    OpportunitySource,
    ResearchFinding,
    ResearchRun,
    ResearchSource,
    utcnow,
)
from app.textutil import jaccard, tokenize, trim_text


def _classify_signal_type(text: str) -> str:
    lower = text.lower()
    if "?" in text or re.search(r"\b(how|why|what|when|should|can i|anyone know)\b", lower):
        return "question"
    if re.search(r"\b(struggl|hard to|frustrat|pain|problem|stuck|fail|broken|burnout)\b", lower):
        return "problem"
    if re.search(r"\b(myth|misconception|wrong about|overrated|stop doing)\b", lower):
        return "misconception"
    if re.search(r"\b(launch|release|update|report|benchmark|study|202\d|new)\b", lower):
        return "development"
    return "interest"


def extract_audience_signals(
    db: Session,
    run: ResearchRun,
    sources: list[ResearchSource],
    first_party_sources: list[FirstPartySource],
) -> list[AudienceSignal]:
    signals: list[AudienceSignal] = []

    for src in sources:
        text = (src.excerpt or src.title or "").strip()
        if not text:
            continue
        sig = AudienceSignal(
            run_id=run.id,
            workspace_id=run.workspace_id,
            brand_id=run.brand_id,
            signal_type=_classify_signal_type(f"{src.title} {src.excerpt}"),
            summary=trim_text(src.title or src.excerpt, 240),
            source_id=src.id,
            first_party_source_id=None,
            source_title=src.title or src.domain or "Source",
            source_url=src.url or "",
            source_excerpt=trim_text(src.excerpt or src.title, 400),
            source_type=src.source_type or "web",
            published_at=src.published_at,
        )
        db.add(sig)
        signals.append(sig)

    for fp in first_party_sources:
        for entry in (fp.entries or [])[:15]:
            entry_text = str(entry.get("text") or "").strip()
            if not entry_text:
                continue
            sig = AudienceSignal(
                run_id=run.id,
                workspace_id=run.workspace_id,
                brand_id=run.brand_id,
                signal_type=_classify_signal_type(entry_text),
                summary=trim_text(entry_text, 240),
                source_id=None,
                first_party_source_id=fp.id,
                source_title=f"Uploaded file: {fp.title}",
                source_url="",
                source_excerpt=trim_text(entry_text, 400),
                source_type="first_party",
                published_at=fp.created_at,
            )
            db.add(sig)
            signals.append(sig)

    db.flush()
    return signals


def compare_theme_with_brand_content(
    theme_text: str,
    brand_items: list[BrandContentItem],
) -> tuple[str, str, list[dict[str, Any]]]:
    if not brand_items:
        return (
            "insufficient_evidence",
            "No existing brand content has been imported or connected yet, so coverage cannot be verified.",
            [],
        )

    theme_kw = set(tokenize(theme_text))
    scored_matches: list[tuple[float, BrandContentItem]] = []
    for item in brand_items:
        item_text = f"{item.title} {item.excerpt} {item.content_text} {' '.join(item.topics or [])}"
        item_kw = set(tokenize(item_text))
        if not theme_kw or not item_kw:
            continue
        overlap = len(theme_kw & item_kw) / max(1, min(len(theme_kw), 6))
        if overlap >= 0.18:
            scored_matches.append((overlap, item))

    scored_matches.sort(key=lambda pair: pair[0], reverse=True)
    matched_payload = [
        {
            "id": item.id,
            "title": item.title,
            "url": item.url,
            "platform": item.platform,
            "source_kind": item.source_kind,
            "excerpt": trim_text(item.excerpt or item.content_text, 220),
        }
        for _, item in scored_matches[:3]
    ]

    if not scored_matches:
        return (
            "not_found_in_reviewed_content",
            f"No meaningful coverage was found across the {len(brand_items)} reviewed brand content item(s).",
            [],
        )

    top_score = scored_matches[0][0]
    if top_score >= 0.5:
        return (
            "covered",
            f"Addressed in {len(scored_matches)} reviewed brand item(s), though fresh audience questions can still inform follow-ups.",
            matched_payload,
        )

    return (
        "partially_covered",
        f"Partially addressed in {len(scored_matches)} reviewed brand item(s), leaving practical angles or audience questions underdeveloped.",
        matched_payload,
    )


def run_missing_conversation_analysis(
    db: Session,
    run: ResearchRun,
    ctx: dict[str, Any],
    window_start: datetime,
    score_fn,
) -> list[ContentOpportunity]:
    sources = db.query(ResearchSource).filter(ResearchSource.run_id == run.id).all()
    first_party = (
        db.query(FirstPartySource)
        .filter(FirstPartySource.workspace_id == run.workspace_id, FirstPartySource.brand_id == run.brand_id)
        .all()
    )
    brand_items = (
        db.query(BrandContentItem)
        .filter(BrandContentItem.workspace_id == run.workspace_id, BrandContentItem.brand_id == run.brand_id)
        .all()
    )

    signals = extract_audience_signals(db, run, sources, first_party)
    if not signals:
        return []

    source_by_id = {s.id: s for s in sources}
    groups: list[list[AudienceSignal]] = []
    for sig in signals:
        placed = False
        for grp in groups:
            if jaccard(grp[0].summary, sig.summary) >= 0.42:
                grp.append(sig)
                placed = True
                break
        if not placed:
            groups.append([sig])

    ranked: list[tuple[float, list[AudienceSignal], dict[str, Any]]] = []
    for grp in groups:
        lead = max(grp, key=lambda item: len(item.source_excerpt or ""))
        scored = score_fn(
            f"{lead.summary} {lead.source_excerpt}",
            ctx,
            lead.published_at,
            lead.source_type,
            window_start,
        )
        if scored["avoid_hits"] and scored["composite"] < 0.35:
            continue
        if scored["composite"] < 0.18 and not scored["pillar_hits"] and lead.source_type != "first_party":
            continue
        ranked.append((scored["composite"], grp, scored))

    ranked.sort(key=lambda item: item[0], reverse=True)
    created_opportunities: list[ContentOpportunity] = []

    for composite, grp, scored in ranked[:8]:
        lead = grp[0]
        independent_keys = {
            (s.source_url or s.first_party_source_id or s.id)
            for s in grp
        }
        indep_count = len(independent_keys)
        recurrence = "recurring" if indep_count >= 2 else ("emerging" if len(grp) >= 2 else "isolated")

        combined_text = " ".join(f"{s.summary} {s.source_excerpt}" for s in grp)
        coverage_status, coverage_explanation, matched_brand = compare_theme_with_brand_content(
            combined_text, brand_items
        )

        pillar_name = scored["pillar_hits"][0] if scored["pillar_hits"] else None
        pillar_id = next((p["id"] for p in ctx["pillars"] if p["name"] == pillar_name), None)

        theme = ConversationTheme(
            run_id=run.id,
            workspace_id=run.workspace_id,
            brand_id=run.brand_id,
            title=trim_text(lead.summary, 240),
            problem_statement=trim_text(lead.source_excerpt, 360),
            why_it_matters=(
                f"Appears across {indep_count} source(s) ({recurrence}) and relates to "
                f"{pillar_name or ctx['industry'] or 'your brand focus'}."
            ),
            audience_segment=trim_text(ctx["audience"] or "Target audience", 500),
            recurrence=recurrence,
            signal_count=len(grp),
            independent_source_count=indep_count,
            coverage_status=coverage_status,
            coverage_explanation=coverage_explanation,
            matched_brand_content=matched_brand,
            signal_ids=[s.id for s in grp],
            source_ids=[s.source_id for s in grp if s.source_id],
        )
        db.add(theme)
        db.flush()

        finding_type = (
            "faq"
            if lead.signal_type == "question"
            else "pain_point"
            if lead.signal_type in {"problem", "frustration"}
            else "trend"
            if recurrence in {"recurring", "emerging"}
            else "development"
            if lead.signal_type == "development"
            else "discussion"
        )
        observed_dates = [s.published_at for s in grp if s.published_at is not None]
        db.add(
            ResearchFinding(
                run_id=run.id,
                workspace_id=run.workspace_id,
                brand_id=run.brand_id,
                finding_type=finding_type,
                title=trim_text(lead.summary, 240),
                description=theme.why_it_matters,
                source_ids=[s.id for s in unique_sources] if False else [src.id for src in grp if src.source_id],
                excerpts=[trim_text(s.source_excerpt, 280) for s in grp[:4]],
                confidence="high" if indep_count >= 2 and composite >= 0.45 else "moderate",
                first_observed_at=min(observed_dates) if observed_dates else run.created_at,
                last_observed_at=max(observed_dates) if observed_dates else utcnow(),
            )
        )

        attached_sources = [source_by_id[s.source_id] for s in grp if s.source_id and s.source_id in source_by_id]
        seen_src_ids: set[str] = set()
        unique_sources: list[ResearchSource] = []
        for src in attached_sources:
            if src.id not in seen_src_ids:
                seen_src_ids.add(src.id)
                unique_sources.append(src)

        evidence = []
        for s in grp[:5]:
            evidence.append(
                {
                    "kind": "first_party" if s.source_type == "first_party" else "excerpt",
                    "source_id": s.source_id,
                    "first_party_source_id": s.first_party_source_id,
                    "title": s.source_title,
                    "text": s.source_excerpt,
                    "url": s.source_url,
                    "source_type": s.source_type,
                    "published_at": s.published_at.isoformat() if s.published_at else None,
                }
            )

        confidence = "high" if indep_count >= 2 and composite >= 0.45 else ("moderate" if unique_sources or grp else "limited")
        limitations: list[str] = []
        if indep_count < 2:
            limitations.append("Observed in a single source so far; treat as an early signal rather than a broad trend.")
        if coverage_status == "insufficient_evidence":
            limitations.append("No existing brand content was available to verify prior coverage.")

        missing_angle = (
            "Address the specific practical question raised in the reviewed evidence without overclaiming."
            if coverage_status != "covered"
            else "Build on existing coverage with a fresh angle grounded in the newest source details."
        )
        why = (
            f"Audience signal ({recurrence}, {indep_count} source(s)) aligns with {pillar_name or ctx['industry'] or 'your brand'}. "
            f"Coverage check: {coverage_explanation}"
        )
        audience_reason = (
            f"Relevant to {ctx['audience'] or 'your target audience'} around {lead.signal_type} discussions."
        )

        components = scored["components"]
        explanation_bits = [
            f"{name.replace('_', ' ')} {int(part['value'] * 100)}: {part['reason']}"
            for name, part in components.items()
        ]
        opportunity = ContentOpportunity(
            run_id=run.id,
            workspace_id=run.workspace_id,
            brand_id=run.brand_id,
            pillar_id=pillar_id,
            theme_id=theme.id,
            topic=trim_text(lead.summary, 400),
            explanation="Supporting evidence: " + " | ".join(f'"{s.source_excerpt[:180]}"' for s in grp[:3]),
            why_it_matters=why,
            audience_reason=audience_reason,
            angles=[
                f"Answer the core audience {lead.signal_type} directly using concrete evidence from the retrieved sources.",
                "Contrast common assumptions with what the reviewed discussions actually show.",
                "Share a practical step-by-step takeaway tailored to your audience.",
            ],
            platforms=list(ctx["platforms"]),
            suggested_format="linkedin_post" if "linkedin" in ctx["platforms"] else "educational",
            scores=scored,
            score_explanation=" ".join(explanation_bits),
            evidence=evidence,
            coverage_status=coverage_status,
            coverage_explanation=coverage_explanation,
            missing_angle=missing_angle,
            confidence=confidence,
            limitations=limitations,
            matched_brand_content=matched_brand,
            research_date=utcnow(),
        )
        db.add(opportunity)
        db.flush()
        for src in unique_sources:
            db.add(OpportunitySource(opportunity_id=opportunity.id, source_id=src.id))
        created_opportunities.append(opportunity)

    return created_opportunities
