from fastapi import Depends, Header, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import InvalidTokenError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import BrandProfile, Membership, User
from app.security import decode_access_token

bearer = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None or not credentials.credentials:
        raise HTTPException(status_code=401, detail="Sign in to continue.")
    try:
        user_id = decode_access_token(credentials.credentials)
    except InvalidTokenError:
        raise HTTPException(status_code=401, detail="Sign in to continue.") from None
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=401, detail="Sign in to continue.")
    return user


def get_membership(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    x_workspace_id: str | None = Header(default=None),
) -> Membership:
    query = db.query(Membership).filter(Membership.user_id == user.id)
    if x_workspace_id:
        query = query.filter(Membership.workspace_id == x_workspace_id)
    membership = query.order_by(Membership.created_at.asc()).first()
    if membership is None:
        raise HTTPException(status_code=404, detail="No workspace is available for this account.")
    return membership


def brand_in_workspace(db: Session, membership: Membership, brand_id: str) -> BrandProfile:
    brand = db.get(BrandProfile, brand_id)
    if brand is None or brand.workspace_id != membership.workspace_id:
        raise HTTPException(status_code=404, detail="Brand not found.")
    return brand
