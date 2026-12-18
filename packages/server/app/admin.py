"""Platform administration. No administrator override exists for private chat."""
from datetime import datetime
from typing import Annotated, Literal
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, EmailStr, Field, SecretStr, model_validator
from sqlalchemy import or_, select, text
from sqlalchemy.exc import IntegrityError
from app.auth import DbSession, get_current_user, require_trusted_origin
from app.account_security import allow_request, invalidate_tokens, issue_token, revoke_sessions
from app.models import AdminAudit, User
from app.permissions import require_role
from app.schemas import UserResponse, Username
from app.admin_users import logically_delete
from app.media_lifecycle import storage_lock, release_media
from app.mailer import MailDeliveryError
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
    username: Username | None = None
    bio: str | None = Field(default=None, max_length=500)
    email: EmailStr | None = Field(default=None, max_length=254)
    reset_avatar: bool = False

    @model_validator(mode='after')
    def explicit_nulls(self):
        for field in ('role', 'is_active', 'username', 'email'):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f'{field} cannot be null.')
        return self

class AdminUserRead(UserResponse):
    bio: str | None
    deleted_at: datetime | None


def lock_administration(db: DbSession, actor: User, password: SecretStr, *, reset_avatar: bool = False) -> User:
    if not allow_request(db, 'admin_step_up', str(actor.id), cooldown=0, maximum=30, window=900):
        raise HTTPException(429, 'Too many administrative attempts. Try later.')
    if reset_avatar:
        storage_lock(db)
    # Match the bootstrap lock. Serialize all staff account mutations before
    # checking the last-admin invariant. NO KEY UPDATE permits foreign-key
    # references from concurrent notifications while we lock parent events.
    db.execute(text('SELECT pg_advisory_xact_lock(73421029)'))
    actor = db.scalar(select(User).where(User.id == actor.id).with_for_update(key_share=True)
        .execution_options(populate_existing=True))
    if actor is None or not actor.is_active:
        raise HTTPException(401, 'Authentication required.')
    require_role(actor, 'ADMIN')
    if not verify_password(password.get_secret_value(), actor.password_hash):
        raise HTTPException(403, 'Current password is incorrect.')
    return actor


@router.get('/users')
def list_users(db: DbSession, actor: Admin, q: Annotated[str, Query(max_length=100)] = '',
               limit: Annotated[int, Query(ge=1, le=100)] = 20,
               offset: Annotated[int, Query(ge=0)] = 0) -> list[AdminUserRead]:
    query = select(User)
    if q.strip():
        term = '%' + q.strip().replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'
        query = query.where(or_(User.username.ilike(term, escape='\\'), User.email.ilike(term, escape='\\'), User.public_id.ilike(term, escape='\\')))
    return list(db.scalars(query.order_by(User.id).offset(offset).limit(limit)))


@router.get('/users/{user_id}', response_model=AdminUserRead)
def read_user(user_id: int, db: DbSession, actor: Admin):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(404, 'User not found.')
    return user


@router.patch('/users/{user_id}', response_model=AdminUserRead, dependencies=[Depends(require_trusted_origin)])
def update_user(user_id: int, body: UserUpdate, db: DbSession, actor: Admin):
    if not body.model_fields_set - {'current_password'}:
        raise HTTPException(422, 'Choose fields to update.')
    actor = lock_administration(db, actor, body.current_password, reset_avatar=body.reset_avatar)
    target = db.scalar(select(User).where(User.id == user_id).with_for_update(key_share=True)
        .execution_options(populate_existing=True))
    if target is None:
        raise HTTPException(404, 'User not found.')
    if target.deleted_at is not None:
        raise HTTPException(409, 'Deleted accounts cannot be changed or restored.')
    role = body.role if body.role is not None else target.role
    active = body.is_active if body.is_active is not None else target.is_active
    if role == 'ADMIN' and active and not target.email_verified:
        raise HTTPException(422, 'Verify the user email before granting an active administrator role.')
    if target.role == 'ADMIN' and target.is_active and (role != 'ADMIN' or not active):
        others = db.scalar(select(User.id).where(User.role == 'ADMIN', User.is_active.is_(True), User.email_verified.is_(True), User.id != target.id).limit(1))
        if others is None:
            raise HTTPException(409, 'Keep at least one active administrator.')
    try:
        fields = ('role', 'is_active', 'username', 'bio', 'avatar_media_id')
        before = {field: getattr(target, field) for field in fields}
        target.role = role; target.is_active = active
        if 'bio' in body.model_fields_set:
            target.bio = body.bio.strip() if body.bio else None
        if body.reset_avatar:
            old_avatar = target.avatar_media_id
            target.avatar_media_id = None
            release_media(db, old_avatar)
        if body.username is not None:
            target.username = body.username
        after = {field: getattr(target, field) for field in fields}
        if before != after:
            if before['role'] != role or before['is_active'] != active:
                revoke_sessions(db, target.id)
                invalidate_tokens(db, target.id)
            db.add(AdminAudit(actor_id=actor.id, target_id=target.id, action='user_updated', changes={'before': before, 'after': after}))
        if body.email is not None and str(body.email).lower() != target.email:
            if not active:
                raise HTTPException(409, 'Activate the account before requesting an email change.')
            email = str(body.email).lower()
            if db.scalar(select(User.id).where(User.email == email, User.id != target.id)):
                raise HTTPException(409, 'This email is already in use.')
            from app.accounts import allow_request_after_password
            if not allow_request_after_password(db, target):
                raise HTTPException(429, 'Please wait before requesting another email change.')
            issue_token(db, target, 'email_change', email)
            db.add(AdminAudit(actor_id=actor.id, target_id=target.id, action='email_change_requested', changes={'requested_email': email}))
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, 'Username or email is already in use.') from exc
    except MailDeliveryError as exc:
        db.rollback()
        raise HTTPException(503, 'Email delivery unavailable. Account changes were not saved.') from exc
    return target


@router.delete('/users/{user_id}', status_code=204, dependencies=[Depends(require_trusted_origin)])
def delete_user(user_id: int, body: AdminInput, db: DbSession, actor: Admin):
    actor = lock_administration(db, actor, body.current_password)
    target = db.scalar(select(User).where(User.id == user_id).with_for_update(key_share=True)
        .execution_options(populate_existing=True))
    if target is None:
        raise HTTPException(404, 'User not found.')
    if target.deleted_at is not None:
        db.commit()
        return
    if target.role == 'ADMIN' and target.is_active:
        other = db.scalar(select(User.id).where(User.id != target.id, User.role == 'ADMIN',
            User.is_active.is_(True), User.email_verified.is_(True)).limit(1))
        if other is None:
            raise HTTPException(409, 'Keep at least one active administrator.')
    logically_delete(db, target, actor)
    db.add(AdminAudit(actor_id=actor.id, target_id=target.id, action='user_deleted', changes={'retention': 'logical'}))
    db.commit()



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
