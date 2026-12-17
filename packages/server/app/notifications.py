"""Durable inbox. Domain writers add notifications in the same transaction.

Realtime delivery remains Jinks' integration: read this inbox after reconnect;
WebSocket events must be sent only after the domain transaction commits.
"""
from datetime import datetime
from typing import Annotated
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select, func, delete
from sqlalchemy.dialects.postgresql import insert
from app.auth import DbSession, get_current_user, require_trusted_origin
from app.models import Notification, User, NotificationMute

router = APIRouter(prefix='/api/notifications', tags=['notifications'])
CurrentUser = Annotated[User, Depends(get_current_user)]

NOTIFICATION_KINDS = (
    'friend_requested',
    'friend_accepted',
    'post_commented',
    'post_liked',
    'event_updated',
    'event_cancelled',
    'event_removed',
)


def notify(db: DbSession, recipient_id: int, actor_id: int, kind: str, resource_id: int):
    if recipient_id == actor_id:
        return
    if db.get(NotificationMute, (recipient_id, kind)) is not None:
        return
    notification = Notification(recipient_id=recipient_id, actor_id=actor_id, kind=kind, resource_id=resource_id)
    db.add(notification)
    transaction = db.get_nested_transaction() or db.get_transaction()
    db.info.setdefault('new_notifications', {}).setdefault(transaction, []).append(notification)


class NotificationResponse(BaseModel):
    id: int
    actor_username: str
    kind: str
    resource_id: int
    read_at: datetime | None
    created_at: datetime


@router.get('')
def list_notifications(db: DbSession, user: CurrentUser, limit: Annotated[int, Query(ge=1, le=100)] = 50) -> list[NotificationResponse]:
    rows = db.execute(select(Notification, User.username).join(User, User.id == Notification.actor_id)
        .where(Notification.recipient_id == user.id).order_by(Notification.id.desc()).limit(limit))
    return [NotificationResponse(id=n.id, actor_username=name, kind=n.kind, resource_id=n.resource_id,
        read_at=n.read_at, created_at=n.created_at) for n, name in rows]


@router.get('/unread-count')
def unread_count(db: DbSession, user: CurrentUser):
    return {'unread_count': db.scalar(select(func.count()).select_from(Notification).where(
        Notification.recipient_id == user.id, Notification.read_at.is_(None)))}


@router.post('/{notification_id}/read', status_code=204, dependencies=[Depends(require_trusted_origin)])
def mark_read(notification_id: int, db: DbSession, user: CurrentUser):
    item = db.scalar(select(Notification).where(Notification.id == notification_id, Notification.recipient_id == user.id))
    if item is None:
        raise HTTPException(404, 'Notification not found.')
    if item.read_at is None:
        item.read_at = func.now()
        db.commit()


def load_settings(db: DbSession, user_id: int) -> dict[str, bool]:
    muted = set(db.scalars(
        select(NotificationMute.kind).where(NotificationMute.user_id == user_id)
    ))
    return {kind: kind not in muted for kind in NOTIFICATION_KINDS}


@router.get('/settings')
def get_settings(db: DbSession, user: CurrentUser) -> dict[str, bool]:
    return load_settings(db, user.id)



@router.patch('/settings', dependencies=[Depends(require_trusted_origin)])
def update_settings(changes: dict[str, bool], db: DbSession, user: CurrentUser) -> dict[str, bool]:
    unknown = set(changes) - set(NOTIFICATION_KINDS)
    if unknown:
        raise HTTPException(422, 'Unknown notification kind.')

    for kind, enabled in changes.items():
        if enabled:
            db.execute(delete(NotificationMute).where(NotificationMute.user_id == user.id, NotificationMute.kind == kind))
        else:
            db.execute(insert(NotificationMute).values(user_id=user.id, kind=kind).on_conflict_do_nothing())
    db.commit()
    return load_settings(db, user.id)
    