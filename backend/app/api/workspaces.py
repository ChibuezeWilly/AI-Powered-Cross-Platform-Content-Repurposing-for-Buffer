from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user, get_membership
from app.models import Membership, User, Workspace
from app.present import workspace_out
from app.schemas import ActiveBrand, MemberCreate, WorkspaceCreate

router = APIRouter(prefix="/workspaces", tags=["workspaces"])


@router.get("")
def list_workspaces(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = []
    memberships = db.query(Membership).filter(Membership.user_id == user.id).order_by(Membership.created_at.asc()).all()
    for membership in memberships:
        workspace = db.get(Workspace, membership.workspace_id)
        if workspace is not None:
            rows.append(workspace_out(workspace, membership))
    return {"workspaces": rows}


@router.post("")
def create_workspace(
    payload: WorkspaceCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    workspace = Workspace(name=payload.name.strip(), owner_id=user.id)
    db.add(workspace)
    db.flush()
    membership = Membership(workspace_id=workspace.id, user_id=user.id, role="owner")
    db.add(membership)
    db.commit()
    db.refresh(workspace)
    return workspace_out(workspace, membership)


@router.post("/{workspace_id}/members")
def add_member(
    workspace_id: str,
    payload: MemberCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    membership = (
        db.query(Membership)
        .filter(Membership.workspace_id == workspace_id, Membership.user_id == user.id)
        .one_or_none()
    )
    if membership is None:
        raise HTTPException(status_code=404, detail="Workspace not found.")
    if membership.role != "owner":
        raise HTTPException(status_code=403, detail="Only a workspace owner can add members.")
    invitee = db.query(User).filter(User.email == payload.email.strip().lower()).one_or_none()
    if invitee is None:
        raise HTTPException(status_code=404, detail="That person needs an account before they can be added.")
    existing = (
        db.query(Membership)
        .filter(Membership.workspace_id == workspace_id, Membership.user_id == invitee.id)
        .one_or_none()
    )
    if existing is not None:
        return {"id": existing.id, "email": invitee.email, "role": existing.role}
    row = Membership(workspace_id=workspace_id, user_id=invitee.id, role=payload.role)
    db.add(row)
    db.commit()
    return {"id": row.id, "email": invitee.email, "role": row.role}


@router.post("/active-brand")
def set_active_brand(
    payload: ActiveBrand,
    membership: Membership = Depends(get_membership),
    db: Session = Depends(get_db),
):
    from app.deps import brand_in_workspace

    brand_in_workspace(db, membership, payload.brand_id)
    membership.active_brand_id = payload.brand_id
    db.commit()
    return {"active_brand_id": membership.active_brand_id}


@router.post("/demo-buffer")
def create_or_get_demo_buffer(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    from app.services.demo_seed import ensure_buffer_demo_workspace

    ws = ensure_buffer_demo_workspace(db, user.id)
    membership = (
        db.query(Membership)
        .filter(Membership.workspace_id == ws.id, Membership.user_id == user.id)
        .one()
    )
    return workspace_out(ws, membership)
