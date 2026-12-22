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


def require_community_writer(db: Session, community_id: int, user: User) -> Community:
    """For writes: lock the live community row, then require an active membership."""
    community = db.scalar(
        select(Community)
        .where(Community.id == community_id, Community.archived_at.is_(None))
        .with_for_update(read=True)  # shared: members write in parallel, owner actions wait
    )
    if community is None:
        raise HTTPException(404, "Community not found.")
    require_community_member(db, community, user)
    return community


def owns_live_community(db: Session, community_id: int, user_id: int) -> bool:
    return db.scalar(
        select(Community.id).where(
            Community.id == community_id,
            Community.owner_id == user_id,
            Community.archived_at.is_(None),
        )
    ) is not None


def audit_content_removal(db, user, owner_id, kind, resource_id):
    if user.role in ('ADMIN', 'MODERATOR'):
        from app.models import AdminAudit
        db.add(AdminAudit(actor_id=user.id, target_id=owner_id, action='content_removed',
            changes={'type': kind, 'resource_id': resource_id}))
