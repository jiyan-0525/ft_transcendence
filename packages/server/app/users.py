from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select

from app.auth import DbSession, get_current_user
from app.models import User

router = APIRouter(prefix="/api/users", tags=["users"])
CurrentUser = Annotated[User, Depends(get_current_user)]


class ProfileResponse(BaseModel):
    id: int
    username: str
    bio: str | None
    avatar_url: str | None
    created_at: datetime
    is_me: bool


def profile_response(user: User, viewer: User) -> ProfileResponse:
    return ProfileResponse(
        id=user.id,
        username=user.username,
        bio=user.bio,
        avatar_url=None,
        created_at=user.created_at,
        is_me=user.id == viewer.id,
    )


@router.get("/{username}", response_model=ProfileResponse)
def get_profile(username: str, db: DbSession, viewer: CurrentUser) -> ProfileResponse:
    user = db.scalar(select(User).where(User.username == username))
    if user is None:
        raise HTTPException(404, "User not found.")
    return profile_response(user, viewer)
