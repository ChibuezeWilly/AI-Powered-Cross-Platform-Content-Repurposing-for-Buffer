from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import brand_in_workspace, get_membership
from app.models import (
    BufferSyncRecord,
    ContentApproval,
    ContentDraft,
    ContentIdea,
    ContentOpportunity,
    GapRecommendation,
    Membership,
    ResearchSource,
    utcnow,
)
from app.present import draft_out, idea_out, source_out
from app.schemas import DecisionIn, GenerateIn, IdeaPatch, RegenerateIn
from app.services.content import generate_ideas, regenerate_section, snapshot_edit
from app.textutil import clean_ready_to_post

router = APIRouter(tags=["ideas"])


@router.post("/ideas/generate")
def generate(
    payload: GenerateIn,
    membership: Membership = Depends(get_membership),
    db: Session = Depends(get_db),
):
    opportunity = db.get(ContentOpportunity, payload.opportunity_id)
    if opportunity is None or opportunity.workspace_id != membership.workspace_id:
        raise HTTPException(status_code=404, detail="Opportunity not found.")
    briefs = [brief.model_dump() for brief in payload.briefs] if payload.briefs else None
    ideas = generate_ideas(db, opportunity, briefs)
    return {"ideas": _ideas_out(db, ideas)}


@router.get("/ideas")
def list_ideas(
    brand_id: str | None = None,
    status: str | None = None,
    membership: Membership = Depends(get_membership),
    db: Session = Depends(get_db),
):
    query = db.query(ContentIdea).filter(ContentIdea.workspace_id == membership.workspace_id)
    if brand_id:
        brand_in_workspace(db, membership, brand_id)
        query = query.filter(ContentIdea.brand_id == brand_id)
    if status:
        query = query.filter(ContentIdea.status == status)
    rows = query.order_by(ContentIdea.updated_at.desc()).limit(100).all()
    return {"ideas": _ideas_out(db, rows)}


@router.get("/ideas/{idea_id}")
def get_idea(idea_id: str, membership: Membership = Depends(get_membership), db: Session = Depends(get_db)):
    return _ideas_out(db, [_idea(db, membership.workspace_id, idea_id)])[0]


@router.delete("/ideas/{idea_id}")
def delete_idea(idea_id: str, membership: Membership = Depends(get_membership), db: Session = Depends(get_db)):
    idea = _idea(db, membership.workspace_id, idea_id)
    db.query(ContentDraft).filter(ContentDraft.idea_id == idea.id).delete(synchronize_session=False)
    db.query(ContentApproval).filter(ContentApproval.idea_id == idea.id).delete(synchronize_session=False)
    db.query(BufferSyncRecord).filter(BufferSyncRecord.idea_id == idea.id).delete(synchronize_session=False)
    db.query(GapRecommendation).filter(GapRecommendation.idea_id == idea.id).update(
        {GapRecommendation.idea_id: None}, synchronize_session=False
    )
    db.delete(idea)
    db.commit()
    return {"deleted": True}


@router.patch("/ideas/{idea_id}")
def patch_idea(
    idea_id: str,
    payload: IdeaPatch,
    membership: Membership = Depends(get_membership),
    db: Session = Depends(get_db),
):
    idea = _idea(db, membership.workspace_id, idea_id)
    changes = payload.model_dump(exclude_unset=True)
    if "body" in changes:
        changes["body"] = clean_ready_to_post(changes["body"])
    if "pillar_id" in changes and changes["pillar_id"]:
        from app.models import ContentPillar

        pillar = db.get(ContentPillar, changes["pillar_id"])
        if pillar is None or pillar.brand_id != idea.brand_id:
            raise HTTPException(status_code=404, detail="Content pillar not found.")
    for key, value in changes.items():
        setattr(idea, key, value)
    idea.updated_at = utcnow()
    snapshot_edit(db, idea)
    if changes.get("status") in {"approved", "needs_review", "archived"}:
        db.add(
            ContentApproval(
                idea_id=idea.id,
                user_id=membership.user_id,
                decision=changes["status"],
                note="",
            )
        )
    db.commit()
    db.refresh(idea)
    return _ideas_out(db, [idea])[0]


@router.post("/ideas/{idea_id}/decision")
def decide(
    idea_id: str,
    payload: DecisionIn,
    membership: Membership = Depends(get_membership),
    db: Session = Depends(get_db),
):
    idea = _idea(db, membership.workspace_id, idea_id)
    idea.status = payload.decision
    idea.body = clean_ready_to_post(idea.body)
    idea.updated_at = utcnow()
    snapshot_edit(db, idea)
    db.add(ContentApproval(idea_id=idea.id, user_id=membership.user_id, decision=payload.decision, note=payload.note.strip()))
    db.commit()
    db.refresh(idea)
    return _ideas_out(db, [idea])[0]


@router.post("/ideas/{idea_id}/regenerate")
def regenerate(
    idea_id: str,
    payload: RegenerateIn,
    membership: Membership = Depends(get_membership),
    db: Session = Depends(get_db),
):
    idea = _idea(db, membership.workspace_id, idea_id)
    return _ideas_out(db, [regenerate_section(db, idea, payload.section)])[0]


@router.post("/ideas/{idea_id}/ai-edit")
def ai_edit(
    idea_id: str,
    payload: dict,
    membership: Membership = Depends(get_membership),
    db: Session = Depends(get_db),
):
    from app.ai.llm import complete_json

    idea = _idea(db, membership.workspace_id, idea_id)
    action = str(payload.get("action") or "improve_clarity")
    text = str(payload.get("text") or idea.body or "").strip()
    tone = str(payload.get("tone") or "").strip()
    instructions = str(payload.get("instructions") or "").strip()
    if not text:
        raise HTTPException(status_code=422, detail="Provide text to revise.")

    action_prompts = {
        "rewrite_selection": "Rewrite the supplied passage for stronger clarity and natural flow while preserving all factual claims.",
        "shorten": "Shorten the supplied text into a tighter, punchier version without losing the core point.",
        "expand": "Expand the supplied text with clearer explanation and structure without inventing unsupported facts or numbers.",
        "improve_clarity": "Improve readability, sentence flow, and structure while keeping the original meaning.",
        "change_tone": f"Rewrite the supplied text in a {tone or 'conversational'} tone while preserving all facts.",
    }
    directive = action_prompts.get(action, action_prompts["improve_clarity"])
    if instructions:
        directive += f" Additional user instructions: {instructions}"

    res = complete_json(
        f"{directive} Return JSON with keys: revised_text (string), summary (string).",
        text[:6000],
        f"studio ai_edit {action}",
    )
    if res.data and str(res.data.get("revised_text") or "").strip():
        return {
            "proposed_text": clean_ready_to_post(str(res.data["revised_text"])),
            "summary": str(res.data.get("summary") or "AI revision ready for review."),
            "note": res.note,
        }

    # Deterministic safe fallback
    if action == "shorten":
        sentences = [s.strip() for s in text.split(".") if s.strip()]
        proposed = ". ".join(sentences[: max(1, len(sentences) // 2)]) + ("." if sentences else "")
    else:
        proposed = clean_ready_to_post(text)
    return {
        "proposed_text": proposed,
        "summary": "Applied deterministic formatting cleanup (AI unavailable).",
        "note": res.note,
    }


@router.post("/ideas/{idea_id}/duplicate")
def duplicate_idea(
    idea_id: str,
    membership: Membership = Depends(get_membership),
    db: Session = Depends(get_db),
):
    orig = _idea(db, membership.workspace_id, idea_id)
    copy = ContentIdea(
        workspace_id=orig.workspace_id,
        brand_id=orig.brand_id,
        opportunity_id=orig.opportunity_id,
        pillar_id=orig.pillar_id,
        status="draft",
        title=f"{orig.title} (Copy)",
        core_message=orig.core_message,
        target_audience=orig.target_audience,
        audience_problem=orig.audience_problem,
        angle=orig.angle,
        hook=orig.hook,
        talking_points=list(orig.talking_points or []),
        cta=orig.cta,
        hashtags=list(orig.hashtags or []),
        platform=orig.platform,
        format=orig.format,
        body=orig.body,
        rich_content=dict(orig.rich_content or {}),
        brief=dict(orig.brief or {}),
        notes=orig.notes,
        source_ids=list(orig.source_ids or []),
        generation_meta={"duplicated_from": orig.id},
    )
    db.add(copy)
    db.flush()
    snapshot_edit(db, copy)
    db.commit()
    db.refresh(copy)
    return _ideas_out(db, [copy])[0]


@router.get("/ideas/{idea_id}/drafts")
def drafts(idea_id: str, membership: Membership = Depends(get_membership), db: Session = Depends(get_db)):
    idea = _idea(db, membership.workspace_id, idea_id)
    rows = db.query(ContentDraft).filter(ContentDraft.idea_id == idea.id).order_by(ContentDraft.created_at.desc()).all()
    return {"drafts": [draft_out(row) for row in rows]}


def _idea(db: Session, workspace_id: str, idea_id: str) -> ContentIdea:
    idea = db.get(ContentIdea, idea_id)
    if idea is None or idea.workspace_id != workspace_id:
        raise HTTPException(status_code=404, detail="Idea not found.")
    return idea


def _ideas_out(db: Session, ideas: list[ContentIdea]) -> list[dict]:
    source_ids = {source_id for idea in ideas for source_id in (idea.source_ids or [])}
    sources = (
        db.query(ResearchSource)
        .filter(ResearchSource.id.in_(source_ids), ResearchSource.workspace_id == ideas[0].workspace_id)
        .all()
        if source_ids and ideas
        else []
    )
    sources_by_id = {source.id: source for source in sources}
    result = []
    for idea in ideas:
        item = idea_out(idea)
        item["body"] = clean_ready_to_post(idea.body)
        item["sources"] = [source_out(sources_by_id[source_id]) for source_id in (idea.source_ids or []) if source_id in sources_by_id]
        result.append(item)
    return result
