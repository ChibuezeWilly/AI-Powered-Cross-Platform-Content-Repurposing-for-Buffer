from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import brand_in_workspace, get_membership
from app.models import ContentApproval, ContentDraft, ContentIdea, ContentOpportunity, Membership, utcnow
from app.present import draft_out, idea_out
from app.schemas import DecisionIn, GenerateIn, IdeaPatch, RegenerateIn
from app.services.content import generate_ideas, regenerate_section, snapshot_edit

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
    return {"ideas": [idea_out(idea) for idea in ideas]}


@router.get("/ideas")
def list_ideas(
    brand_id: str,
    status: str | None = None,
    membership: Membership = Depends(get_membership),
    db: Session = Depends(get_db),
):
    brand_in_workspace(db, membership, brand_id)
    query = db.query(ContentIdea).filter(ContentIdea.workspace_id == membership.workspace_id, ContentIdea.brand_id == brand_id)
    if status:
        query = query.filter(ContentIdea.status == status)
    rows = query.order_by(ContentIdea.updated_at.desc()).limit(100).all()
    return {"ideas": [idea_out(row) for row in rows]}


@router.get("/ideas/{idea_id}")
def get_idea(idea_id: str, membership: Membership = Depends(get_membership), db: Session = Depends(get_db)):
    return idea_out(_idea(db, membership.workspace_id, idea_id))


@router.patch("/ideas/{idea_id}")
def patch_idea(
    idea_id: str,
    payload: IdeaPatch,
    membership: Membership = Depends(get_membership),
    db: Session = Depends(get_db),
):
    idea = _idea(db, membership.workspace_id, idea_id)
    changes = payload.model_dump(exclude_unset=True)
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
    return idea_out(idea)


@router.post("/ideas/{idea_id}/decision")
def decide(
    idea_id: str,
    payload: DecisionIn,
    membership: Membership = Depends(get_membership),
    db: Session = Depends(get_db),
):
    idea = _idea(db, membership.workspace_id, idea_id)
    idea.status = payload.decision
    idea.updated_at = utcnow()
    snapshot_edit(db, idea)
    db.add(ContentApproval(idea_id=idea.id, user_id=membership.user_id, decision=payload.decision, note=payload.note.strip()))
    db.commit()
    db.refresh(idea)
    return idea_out(idea)


@router.post("/ideas/{idea_id}/regenerate")
def regenerate(
    idea_id: str,
    payload: RegenerateIn,
    membership: Membership = Depends(get_membership),
    db: Session = Depends(get_db),
):
    idea = _idea(db, membership.workspace_id, idea_id)
    return idea_out(regenerate_section(db, idea, payload.section))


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
