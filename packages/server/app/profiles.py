"""Minimal authenticated profile/avatar integration, without private account fields."""
from datetime import datetime
from typing import Annotated
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.auth import DbSession, get_current_user, require_trusted_origin
from app.models import User, MediaFile
from app.media_lifecycle import storage_lock, bind_media, release_media

router = APIRouter(prefix='/api/users', tags=['profiles'])
CurrentUser = Annotated[User, Depends(get_current_user)]


class ProfileResponse(BaseModel):
    id: int
    username: str
    public_id: str
    avatar_url: str | None
    bio: str | None
    created_at: datetime
    is_me: bool


class AvatarInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    media_id: int = Field(gt=0)


class ProfileInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    bio: str | None = Field(default=None, max_length=500)


def profile(user: User, viewer: User) -> ProfileResponse:
    return ProfileResponse(id=user.id, username=user.username, public_id=user.public_id,
                           avatar_url=user.avatar_url, bio=user.bio, created_at=user.created_at, is_me=user.id == viewer.id)


@router.get('/by-username/{username}')
def by_username(username: str, db: DbSession, user: CurrentUser) -> ProfileResponse:
    target = db.scalar(select(User).where(User.username == username, User.is_active.is_(True)))
    if target is None:
        raise HTTPException(404, 'User not found.')
    return profile(target, user)


@router.get('/by-public-id/{public_id}')
def by_public_id(public_id: str, db: DbSession, user: CurrentUser) -> ProfileResponse:
    target = db.scalar(select(User).where(User.public_id == public_id.strip().upper(), User.is_active.is_(True)))
    if target is None:
        raise HTTPException(404, 'User not found.')
    return profile(target, user)


@router.patch('/me', dependencies=[Depends(require_trusted_origin)])
def update_profile(body: ProfileInput, db: DbSession, user: CurrentUser) -> ProfileResponse:
    if 'bio' in body.model_fields_set:
        user.bio = body.bio.strip() or None if body.bio is not None else None
    db.commit()
    return profile(user, user)


@router.put('/me/avatar', dependencies=[Depends(require_trusted_origin)])
def set_avatar(body: AvatarInput, db: DbSession, user: CurrentUser) -> ProfileResponse:
    storage_lock(db)
    db.refresh(user)
    previous_id = user.avatar_media_id
    media = db.get(MediaFile, body.media_id)
    if media is None or media.owner_id != user.id:
        raise HTTPException(404, 'Image not found.')
    user.avatar_media_id = media.id
    bind_media(db, media)
    if previous_id != media.id:
        release_media(db, previous_id)
    db.commit()
    return profile(user, user)


@router.delete('/me/avatar', dependencies=[Depends(require_trusted_origin)])
def reset_avatar(db: DbSession, user: CurrentUser) -> ProfileResponse:
    storage_lock(db)
    db.refresh(user)
    previous_id = user.avatar_media_id
    user.avatar_media_id = None
    release_media(db, previous_id)
    db.commit()
    return profile(user, user)


@router.get('/by-id/{user_id}')
def by_id(user_id: int, db: DbSession, user: CurrentUser) -> ProfileResponse:
    target = db.get(User, user_id)
    if target is None or not target.is_active:
        raise HTTPException(404, 'User not found.')
    return profile(target, user)


@router.get('/{identifier}')
def by_identifier(identifier: str, db: DbSession, user: CurrentUser) -> ProfileResponse:
    """Resolve exact usernames first; retain the legacy numeric-ID URL as a fallback.

    Use /by-id/{user_id} to address an internal ID unambiguously when a numeric
    username exists. Public User IDs use /by-public-id/{public_id}.
    """
    target = db.scalar(select(User).where(User.username == identifier))
    if target is None and identifier.isascii() and identifier.isdecimal():
        # Avoid overflowing PostgreSQL's INTEGER when an unknown numeric name is supplied.
        if len(identifier) <= 10 and 0 < int(identifier) <= 2_147_483_647:
            target = db.get(User, int(identifier))
    if target is None or not target.is_active:
        raise HTTPException(404, 'User not found.')
    return profile(target, user)
