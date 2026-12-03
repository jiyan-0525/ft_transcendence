from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select

from app.auth import DbSession, get_current_user, require_trusted_origin
from app.media import AVATAR_MAX_BYTES, delete_image, image_file, image_media_type, read_image, save_image
from app.models import User

router = APIRouter(prefix="/api/users", tags=["users"])
CurrentUser = Annotated[User, Depends(get_current_user)]


class BioInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bio: str | None = Field(max_length=500)

    @field_validator("bio")
    @classmethod
    def normalize_bio(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None


class ProfileResponse(BaseModel):
    id: int
    username: str
    bio: str | None
    avatar_url: str | None
    created_at: datetime
    is_me: bool


def profile_response(user: User, viewer: User) -> ProfileResponse:
    avatar_url = None
    if user.avatar_path and user.avatar_updated_at:
        version = int(user.avatar_updated_at.timestamp())
        avatar_url = f"/api/users/{user.username}/avatar?v={version}"
    return ProfileResponse(
        id=user.id,
        username=user.username,
        bio=user.bio,
        avatar_url=avatar_url,
        created_at=user.created_at,
        is_me=user.id == viewer.id,
    )


@router.patch("/me", response_model=ProfileResponse, dependencies=[Depends(require_trusted_origin)])
def update_my_bio(body: BioInput, db: DbSession, viewer: CurrentUser) -> ProfileResponse:
    viewer.bio = body.bio
    db.commit()
    db.refresh(viewer)
    return profile_response(viewer, viewer)


@router.put("/me/avatar", response_model=ProfileResponse, dependencies=[Depends(require_trusted_origin)])
def upload_my_avatar(
    db: DbSession, viewer: CurrentUser, file: Annotated[UploadFile, File()]
) -> ProfileResponse:
    data, mime = read_image(file, AVATAR_MAX_BYTES)
    relative_path = save_image("avatars", data, mime)

    old_path = viewer.avatar_path
    viewer.avatar_path = relative_path
    viewer.avatar_updated_at = datetime.now(UTC)
    db.commit()
    db.refresh(viewer)
    delete_image(old_path)
    return profile_response(viewer, viewer)


@router.delete("/me/avatar", response_model=ProfileResponse, dependencies=[Depends(require_trusted_origin)])
def delete_my_avatar(db: DbSession, viewer: CurrentUser) -> ProfileResponse:
    old_path = viewer.avatar_path
    viewer.avatar_path = None
    viewer.avatar_updated_at = datetime.now(UTC)
    db.commit()
    db.refresh(viewer)
    delete_image(old_path)
    return profile_response(viewer, viewer)


@router.get("/{username}", response_model=ProfileResponse)
def get_profile(username: str, db: DbSession, viewer: CurrentUser) -> ProfileResponse:
    user = db.scalar(select(User).where(User.username == username))
    if user is None:
        raise HTTPException(404, "User not found.")
    return profile_response(user, viewer)


@router.get("/{username}/avatar")
def get_avatar(username: str, db: DbSession, viewer: CurrentUser) -> FileResponse:
    user = db.scalar(select(User).where(User.username == username))
    if user is None:
        raise HTTPException(404, "User not found.")
    if not user.avatar_path:
        raise HTTPException(404, "This user has no uploaded avatar.")
    path = image_file(user.avatar_path)
    if not path.is_file():
        raise HTTPException(404, "This user has no uploaded avatar.")
    return FileResponse(path, media_type=image_media_type(user.avatar_path))
