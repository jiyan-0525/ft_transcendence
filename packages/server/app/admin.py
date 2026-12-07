"""Platform administration. No administrator override exists for private chat."""
from typing import Annotated, Literal
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy import or_, select
from app.auth import DbSession, get_current_user, require_trusted_origin
from app.account_security import allow_request, invalidate_tokens, lock_user, revoke_sessions
from app.models import AdminAudit, User
from app.permissions import require_role
from app.schemas import UserResponse
from app.security import verify_password

router = APIRouter(prefix='/api/admin', tags=['administration'])


def require_admin(user: Annotated[User, Depends(get_current_user)]) -> User:
    require_role(user, 'ADMIN')
    return user

Admin = Annotated[User, Depends(require_admin)]

class AdminInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    current_password: SecretStr = Field(min_length=1, max_length=128)

class UserUpdate(AdminInput):
    role: Literal['ADMIN', 'MODERATOR', 'USER'] | None = None
    is_active: bool | None = None


def lock_administration(db: DbSession, actor: User, password: SecretStr) -> User:
    if not allow_request(db, 'admin_step_up', str(actor.id), cooldown=0, maximum=30, window=900):
        raise HTTPException(429, 'Too many administrative attempts. Try later.')
    # Consistent lock order serializes role changes and prevents two admins
    # concurrently removing the last active administrator.
    list(db.scalars(select(User).where(User.role == 'ADMIN').order_by(User.id)
        .with_for_update().execution_options(populate_existing=True)))
    actor = lock_user(db, actor.id)
    require_role(actor, 'ADMIN')
    if not verify_password(password.get_secret_value(), actor.password_hash):
        raise HTTPException(403, 'Current password is incorrect.')
    return actor


@router.get('/users')
def list_users(db: DbSession, actor: Admin, q: Annotated[str, Query(max_length=100)] = '',
               limit: Annotated[int, Query(ge=1, le=100)] = 20,
               offset: Annotated[int, Query(ge=0)] = 0) -> list[UserResponse]:
    query = select(User)
    if q.strip():
        term = '%' + q.strip().replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'
        query = query.where(or_(User.username.ilike(term, escape='\\'), User.email.ilike(term, escape='\\'), User.public_id.ilike(term, escape='\\')))
    return list(db.scalars(query.order_by(User.id).offset(offset).limit(limit)))


@router.get('/users/{user_id}', response_model=UserResponse)
def read_user(user_id: int, db: DbSession, actor: Admin):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(404, 'User not found.')
    return user


@router.patch('/users/{user_id}', response_model=UserResponse, dependencies=[Depends(require_trusted_origin)])
def update_user(user_id: int, body: UserUpdate, db: DbSession, actor: Admin):
    if body.role is None and body.is_active is None:
        raise HTTPException(422, 'Choose a role or active status.')
    actor = lock_administration(db, actor, body.current_password)
    target = db.get(User, user_id, with_for_update=True, populate_existing=True)
    if target is None:
        raise HTTPException(404, 'User not found.')
    role = body.role if body.role is not None else target.role
    active = body.is_active if body.is_active is not None else target.is_active
    if role == 'ADMIN' and active and not target.email_verified:
        raise HTTPException(422, 'Verify the user email before granting an active administrator role.')
    if target.role == 'ADMIN' and target.is_active and (role != 'ADMIN' or not active):
        others = db.scalar(select(User.id).where(User.role == 'ADMIN', User.is_active.is_(True), User.email_verified.is_(True), User.id != target.id).limit(1))
        if others is None:
            raise HTTPException(409, 'Keep at least one active administrator.')
    before = {'role': target.role, 'is_active': target.is_active}
    target.role = role; target.is_active = active
    after = {'role': role, 'is_active': active}
    if before != after:
        revoke_sessions(db, target.id)
        invalidate_tokens(db, target.id)
        db.add(AdminAudit(actor_id=actor.id, target_id=target.id, action='user_updated', changes={'before': before, 'after': after}))
    db.commit()
    return target


@router.post('/users/{user_id}/revoke-sessions', status_code=204, dependencies=[Depends(require_trusted_origin)])
def revoke_user_sessions(user_id: int, body: AdminInput, db: DbSession, actor: Admin):
    actor = lock_administration(db, actor, body.current_password)
    if db.get(User, user_id, with_for_update=True) is None:
        raise HTTPException(404, 'User not found.')
    revoke_sessions(db, user_id)
    invalidate_tokens(db, user_id)
    db.add(AdminAudit(actor_id=actor.id, target_id=user_id, action='sessions_revoked', changes={}))
    db.commit()


@router.get('/audit')
def list_audit(db: DbSession, actor: Admin, limit: Annotated[int, Query(ge=1, le=100)] = 50):
    rows = db.scalars(select(AdminAudit).order_by(AdminAudit.id.desc()).limit(limit))
    return [{'id': row.id, 'actor_id': row.actor_id, 'target_id': row.target_id, 'action': row.action,
             'changes': row.changes, 'created_at': row.created_at} for row in rows]
