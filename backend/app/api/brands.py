from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import brand_in_workspace, get_membership
from app.models import BrandProfile, Membership
from app.present import brand_out
from app.schemas import BrandWrite
from app.services.brands import save_brand

router = APIRouter(prefix="/brands", tags=["brands"])


@router.get("")
def list_brands(membership: Membership = Depends(get_membership), db: Session = Depends(get_db)):
    brands = (
        db.query(BrandProfile)
        .filter(BrandProfile.workspace_id == membership.workspace_id)
        .order_by(BrandProfile.created_at.asc())
        .all()
    )
    return {"brands": [brand_out(brand) for brand in brands], "active_brand_id": membership.active_brand_id}


@router.post("")
def create_brand(
    payload: BrandWrite,
    membership: Membership = Depends(get_membership),
    db: Session = Depends(get_db),
):
    brand = save_brand(db, membership, payload)
    return brand_out(brand)


@router.get("/{brand_id}")
def get_brand(brand_id: str, membership: Membership = Depends(get_membership), db: Session = Depends(get_db)):
    return brand_out(brand_in_workspace(db, membership, brand_id))


@router.put("/{brand_id}")
def update_brand(
    brand_id: str,
    payload: BrandWrite,
    membership: Membership = Depends(get_membership),
    db: Session = Depends(get_db),
):
    brand = brand_in_workspace(db, membership, brand_id)
    return brand_out(save_brand(db, membership, payload, brand))


@router.delete("/{brand_id}")
def delete_brand(brand_id: str, membership: Membership = Depends(get_membership), db: Session = Depends(get_db)):
    brand = brand_in_workspace(db, membership, brand_id)
    next_brand = (
        db.query(BrandProfile)
        .filter(BrandProfile.workspace_id == membership.workspace_id, BrandProfile.id != brand.id)
        .order_by(BrandProfile.created_at.asc())
        .first()
    )
    if membership.active_brand_id == brand.id:
        membership.active_brand_id = next_brand.id if next_brand else None
    db.delete(brand)
    db.commit()
    return {"deleted": True, "active_brand_id": membership.active_brand_id}
