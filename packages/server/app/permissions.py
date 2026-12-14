from fastapi import HTTPException

from app.models import User


def require_role(user: User, *roles: str) -> None:
    if user.role not in roles:
        raise HTTPException(403, "You do not have permission for this action.")


def require_owner(user: User, owner_id: int) -> None:
    if user.id != owner_id:
        raise HTTPException(403, "Only the owner can perform this action.")


def audit_content_removal(db, user, owner_id, kind, resource_id):
    if user.role in ('ADMIN', 'MODERATOR'):
        from app.models import AdminAudit
        db.add(AdminAudit(actor_id=user.id, target_id=owner_id, action='content_removed',
            changes={'type': kind, 'resource_id': resource_id}))
