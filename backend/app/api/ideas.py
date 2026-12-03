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
