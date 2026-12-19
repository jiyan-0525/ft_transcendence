from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Community, CommunityMember, User


def require_role(user: User, *roles: str) -> None:
    if user.role not in roles:
        raise HTTPException(403, "You do not have permission for this action.")


def require_owner(user: User, owner_id: int) -> None:
    if user.id != owner_id:
        raise HTTPException(403, "Only the owner can perform this action.")
    
def active_membership(db: Session, community_id: int, user_id: int) -> CommunityMember | None:
    """The user's ACTIVE membership row in this community, or None."""
    return db.scalar(
        select(CommunityMember).where(
            CommunityMember.community_id == community_id,
            CommunityMember.user_id == user_id,
            CommunityMember.status == "ACTIVE",
        )
    )


def require_community_member(db: Session, community: Community, user: User) -> CommunityMember:
    membership = active_membership(db, community.id, user.id)
    if membership is None:
        raise HTTPException(403, "Join this community to do that.")
    return membership


def require_community_owner(db: Session, community: Community, user: User) -> CommunityMember:
    membership = active_membership(db, community.id, user.id)
    if membership is None or membership.role != "OWNER":
        raise HTTPException(403, "Only the community owner can perform this action.")
    return membership