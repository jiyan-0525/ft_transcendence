"""Shared storage transaction rules. All domain bindings must use this lock.

A PostgreSQL transaction advisory lock serializes short storage writes across
API workers and the collector. Image decoding happens outside this lock.
The collector only deletes images with no avatar/post references after retention.
"""
from datetime import datetime, timedelta, UTC
from math import ceil
from pathlib import Path
import logging
import re
import shutil

from fastapi import HTTPException
from sqlalchemy import select, func, text
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Article, MediaFile, MediaUploadWindow, User, Post, ListingMedia, Event

logger = logging.getLogger(__name__)
MANAGED_KEY = re.compile(r"[0-9a-f]{32}\.(?:jpg|png|webp)")


def storage_lock(db: Session) -> None:
    # Fixed namespace, transaction-scoped, shared by every binding and collector.
    db.execute(text('SELECT pg_advisory_xact_lock(1835361385, 1)'))


def consume_attempt(db: Session, user_id: int) -> None:
    storage_lock(db)
    now = datetime.now(UTC)
    window = db.get(MediaUploadWindow, user_id)
    if window is None:
        db.add(MediaUploadWindow(user_id=user_id, started_at=now, attempts=1))
    elif now >= window.started_at + timedelta(seconds=settings.media_rate_seconds):
        window.started_at, window.attempts = now, 1
    elif window.attempts >= settings.media_upload_attempts:
        retry = max(1, ceil((window.started_at + timedelta(seconds=settings.media_rate_seconds) - now).total_seconds()))
        raise HTTPException(429, 'Too many upload attempts. Try again later.', headers={'Retry-After': str(retry)})
    else:
        window.attempts += 1
    # Persist before decoding: malformed uploads and subsequent failures also count.
    db.commit()


def check_capacity(db: Session, user_id: int, size: int, directory: Path) -> None:
    # Caller holds storage_lock until the file AND metadata commit.
    count, used = db.execute(select(func.count(), func.coalesce(func.sum(MediaFile.size_bytes), 0))
                            .where(MediaFile.owner_id == user_id)).one()
    if count >= settings.media_user_max_files or used + size > settings.media_user_max_bytes:
        raise HTTPException(409, 'Your image storage quota is full. Unused images are reclaimed after retention.')
    total = db.scalar(select(func.coalesce(func.sum(MediaFile.size_bytes), 0)))
    if total + size > settings.media_total_max_bytes:
        raise HTTPException(503, 'Image storage is full. Try again after cleanup.')
    if shutil.disk_usage(directory).free < size + settings.media_min_free_bytes:
        raise HTTPException(503, 'Insufficient image storage space.')


def referenced(db: Session, media_id: int) -> bool:
    return (db.scalar(select(User.id).where(User.avatar_media_id == media_id).limit(1)) is not None
            or db.scalar(select(Post.id).where(Post.media_id == media_id).limit(1)) is not None
            or db.scalar(select(Article.id).where(Article.cover_media_id == media_id).limit(1)) is not None
            or db.scalar(select(ListingMedia.id).where(ListingMedia.media_id == media_id).limit(1)) is not None
            or db.scalar(select(Event.id).where(Event.cover_media_id == media_id).limit(1)) is not None
            )


def bind_media(db: Session, media: MediaFile) -> None:
    media.unreferenced_since = None


def release_media(db: Session, media_id: int | None) -> None:
    if media_id is None:
        return
    db.flush()
    media = db.get(MediaFile, media_id)
    if media is not None and not referenced(db, media_id):
        media.unreferenced_since = datetime.now(UTC)


def collect_unused(db: Session) -> dict[str, int]:
    # Import locally to keep storage path validation in one place.
    from app.media import media_path
    storage_lock(db)
    cutoff = datetime.now(UTC) - timedelta(hours=settings.media_unused_hours)
    rows = db.scalars(select(MediaFile).where(MediaFile.unreferenced_since <= cutoff)
                      .order_by(MediaFile.id).limit(settings.media_cleanup_batch)).all()
    deleted = failed = loose_files = 0
    for row in rows:
        if referenced(db, row.id):
            # Repair an old marker; a valid binding always wins over retention.
            row.unreferenced_since = None
            continue
        try:
            media_path(row.storage_key).unlink(missing_ok=True)
        except (OSError, HTTPException):
            failed += 1
            continue  # Keep metadata so the next run can retry.
        db.delete(row)
        deleted += 1
    db.flush()
    # A process killed between exclusive file creation and DB commit can leave
    # a file without metadata. Only our UUID names, old enough, are eligible.
    root = settings.media_root.resolve()
    if root.is_dir():
        keys = set(db.scalars(select(MediaFile.storage_key)))
        for path in root.iterdir():
            if loose_files >= settings.media_cleanup_batch:
                break
            if not MANAGED_KEY.fullmatch(path.name) or path.name in keys or path.is_symlink():
                continue
            try:
                if path.is_file() and path.stat().st_mtime <= cutoff.timestamp():
                    media_path(path.name).unlink(missing_ok=True)
                    loose_files += 1
            except (OSError, HTTPException):
                failed += 1
    db.commit()
    return {'deleted_media': deleted, 'deleted_loose_files': loose_files, 'failed': failed}


def cleanup_once() -> dict[str, int]:
    from app.database import SessionLocal
    with SessionLocal() as db:
        return collect_unused(db)


async def cleanup_loop() -> None:
    import anyio
    while True:
        await anyio.sleep(settings.media_cleanup_seconds)
        try:
            result = await anyio.to_thread.run_sync(cleanup_once)
            if any(result.values()):
                logger.info('Media cleanup: %s', result)
        except Exception:
            # No credentials, paths or file bytes in logs. Retry on next interval.
            logger.warning('Media cleanup failed; will retry on the next interval.')


if __name__ == '__main__':
    import json
    print(json.dumps(cleanup_once()))
