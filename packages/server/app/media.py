"""Private, unattached images. Domain bindings must authorize future shared reads."""
from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import Annotated
from uuid import uuid4
import warnings

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from fastapi.responses import FileResponse
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel
from sqlalchemy import select

from app.auth import DbSession, get_current_user, require_trusted_origin
from app.config import settings
from app.models import Article, MediaFile, User, Post, Listing, ListingMedia, Event
from app.visibility import post_read_condition
from app.media_lifecycle import consume_attempt, storage_lock, check_capacity

router = APIRouter(prefix="/api/media", tags=["media"])
CurrentUser = Annotated[User, Depends(get_current_user)]
FORMATS = {"JPEG": ("image/jpeg", ".jpg"), "PNG": ("image/png", ".png"), "WEBP": ("image/webp", ".webp")}


class MediaResponse(BaseModel):
    id: int
    owner_id: int
    content_type: str
    size_bytes: int
    width: int
    height: int
    created_at: datetime
    url: str


def normalize_image(data: bytes) -> tuple[bytes, str, str, int, int]:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(data)) as source:
                fmt = source.format
                if fmt not in FORMATS:
                    raise HTTPException(415, "Use JPEG, PNG or WebP images.")
                if source.width * source.height > settings.media_max_pixels:
                    raise HTTPException(413, "Image dimensions are too large.")
                if getattr(source, "n_frames", 1) != 1:
                    raise HTTPException(415, "Animated images are not supported.")
                source.verify()
            with Image.open(BytesIO(data)) as source:
                # Re-encode pixels: discard embedded payloads and identifying metadata.
                oriented = ImageOps.exif_transpose(source)
                mode = "RGB" if fmt == "JPEG" else "RGBA"
                clean = Image.new(mode, oriented.size)
                clean.paste(oriented.convert(mode))
                out = BytesIO()
                clean.save(out, format=fmt)
                result = out.getvalue()
                if len(result) > settings.media_max_bytes:
                    raise HTTPException(413, "Processed image is too large.")
                mime, extension = FORMATS[fmt]
                return result, mime, extension, clean.width, clean.height
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise HTTPException(413, "Image dimensions are too large.") from exc
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError) as exc:
        raise HTTPException(415, "Invalid or damaged image.") from exc


def media_path(storage_key: str) -> Path:
    root = settings.media_root.resolve()
    path = (root / storage_key).resolve()
    if path.parent != root:
        raise HTTPException(404, "Image not found.")
    return path


@router.post("", status_code=201, dependencies=[Depends(require_trusted_origin)])
def upload_image(file: UploadFile, db: DbSession, user: CurrentUser) -> MediaResponse:
    try:
        consume_attempt(db, user.id)
        data = file.file.read(settings.media_max_bytes + 1)
    finally:
        file.file.close()
    if len(data) > settings.media_max_bytes:
        raise HTTPException(413, "Image exceeds the upload limit.")
    data, mime, extension, width, height = normalize_image(data)
    # Neither the filename nor client MIME determines the storage path or type.
    key = uuid4().hex + extension
    path = media_path(key)
    path.parent.mkdir(parents=True, exist_ok=True)
    storage_lock(db)
    check_capacity(db, user.id, len(data), path.parent)
    row = MediaFile(owner_id=user.id, storage_key=key, content_type=mime,
                    size_bytes=len(data), width=width, height=height)
    # Exclusive creation must succeed before this request owns cleanup rights.
    # FileExistsError must never unlink a pre-existing file.
    target = path.open("xb")
    try:
        with target:
            target.write(data)
        db.add(row)
        db.flush()
        db.refresh(row)
        result = MediaResponse(id=row.id, owner_id=row.owner_id, content_type=row.content_type,
                               size_bytes=row.size_bytes, width=row.width, height=row.height,
                               created_at=row.created_at, url=f"/api/media/{row.id}")
        db.commit()
    except Exception:
        db.rollback()
        path.unlink(missing_ok=True)
        raise
    return result


@router.get("/{media_id}")
def read_image(media_id: int, db: DbSession, user: CurrentUser) -> FileResponse:
    row = db.get(MediaFile, media_id)
    # Profile avatars and marketplace listing images are visible to logged-in users; post images follow the feed.
    shared_avatar = db.scalar(select(User.id).where(User.avatar_media_id == media_id, User.is_active.is_(True)).limit(1))
    shared_post = db.scalar(select(Post.id).where(Post.media_id == media_id, post_read_condition(user.id)).limit(1))
    shared_article = db.scalar(
        select(Article.id)
        .join(User, Article.author_id == User.id)
        .where(Article.cover_media_id == media_id, Article.published_at.is_not(None), User.is_active.is_(True))
        .limit(1)
    )
    shared_listing = db.scalar(
        select(ListingMedia.id)
        .join(Listing, ListingMedia.listing_id == Listing.id)
        .join(User, Listing.seller_id == User.id)
        .where(ListingMedia.media_id == media_id, User.is_active.is_(True))
        .limit(1)
    )

    shared_event = db.scalar(
        select(Event.id)
        .join(User, Event.organizer_id == User.id)
        .where(
            Event.cover_media_id == media_id,
            User.is_active.is_(True),
        )
        .limit(1)
    )

    if row is None or (
        row.owner_id != user.id
        and shared_avatar is None
        and shared_post is None
        and shared_article is None
        and shared_listing is None
        and shared_event is None
    ):
        raise HTTPException(404, "Image not found.")
    path = media_path(row.storage_key)
    if not path.is_file():
        raise HTTPException(404, "Image not found.")
    return FileResponse(path, media_type=row.content_type, headers={
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
        "Content-Disposition": "inline",
    })
