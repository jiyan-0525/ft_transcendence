"""Organizer controls. All attendance and capacity writes lock the parent event.

Notifications and domain changes commit together. Live delivery is a separate
integration and must happen only after a successful transaction commit.
"""
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from sqlalchemy import func, select

from app.auth import DbSession, get_current_user, require_trusted_origin
from app.event_management_schemas import (
    EventCancel, EventUpdate, ParticipantList, ParticipantRead,
)
from app.event_schemas import EventRead, ParticipantStatus
from app.events import (
    bind_owned_cover, confirmed_count, event_responses, find_registration,
    lock_event, require_open_event,
)
from app.media_lifecycle import release_media, storage_lock
from app.models import AdminAudit, Event, EventParticipant, User
from app.notifications import notify

router = APIRouter(prefix="/api/events", tags=["events"])
CurrentUser = Annotated[User, Depends(get_current_user)]
EventId = Annotated[int, Path(ge=1, le=2147483647)]
UserId = Annotated[int, Path(ge=1, le=2147483647)]


def require_organizer(event: Event, user: User) -> None:
    # Platform roles do not implicitly confer organizer powers.
    if event.organizer_id != user.id:
        raise HTTPException(403, "Only the organizer can manage this event.")


def managed_response(db: DbSession, event: Event, user: User) -> EventRead:
    return event_responses(db, [(event, db.get(User, event.organizer_id))], user)[0]


def notify_attendees(db: DbSession, event: Event, actor: User, kind: str) -> None:
    recipients = list(db.scalars(
        select(EventParticipant.user_id).where(
            EventParticipant.event_id == event.id,
            EventParticipant.status == "GOING",
        )
    ))
    for recipient_id in recipients:
        # The shared helper suppresses self-notifications.
        notify(db, recipient_id, actor.id, kind, event.id)


@router.patch(
    "/{event_id}", response_model=EventRead,
    dependencies=[Depends(require_trusted_origin)],
)
def update_event(
    event_id: EventId, body: EventUpdate, db: DbSession, user: CurrentUser,
) -> EventRead:
    # Always acquire the storage lock BEFORE the event row lock.
    # The collector and other cover writes use this same storage lock.
    if "cover_media_id" in body.model_fields_set:
        storage_lock(db)
    event = lock_event(db, event_id)
    require_organizer(event, user)
    require_open_event(event)

    changes = body.model_dump(exclude_unset=True)
    starts_at = changes.get("starts_at", event.starts_at)
    ends_at = changes.get("ends_at", event.ends_at)
    if starts_at <= datetime.now(UTC):
        raise HTTPException(422, "starts_at must be in the future.")
    if ends_at <= starts_at:
        raise HTTPException(422, "ends_at must be later than starts_at.")

    capacity = changes.get("capacity", event.capacity)
    if capacity < confirmed_count(db, event.id):
        raise HTTPException(409, "Capacity cannot be below confirmed registrations.")

    if "cover_media_id" in changes:
        changes["cover_media_id"] = bind_owned_cover(db, user, changes["cover_media_id"])

    actual_changes = {
        key: value for key, value in changes.items()
        if getattr(event, key) != value
    }
    if actual_changes:
        previous_cover = event.cover_media_id
        for key, value in actual_changes.items():
            setattr(event, key, value)
        event.updated_at = datetime.now(UTC)
        if "cover_media_id" in actual_changes:
            release_media(db, previous_cover)
        notify_attendees(db, event, user, "event_updated")

    db.flush()
    result = managed_response(db, event, user)
    db.commit()
    return result


@router.post(
    "/{event_id}/cancel", response_model=EventRead,
    dependencies=[Depends(require_trusted_origin)],
)
def cancel_event(
    event_id: EventId, db: DbSession, user: CurrentUser,
    body: EventCancel | None = None,
) -> EventRead:
    event = lock_event(db, event_id)
    staff = user.id != event.organizer_id and user.role in ('ADMIN', 'MODERATOR')
    if not staff:
        require_organizer(event, user)
    elif body is None or not body.reason:
        raise HTTPException(422, 'A moderation reason is required.')

    if event.status != "CANCELLED":
        require_open_event(event)
        # Capture GOING recipients before transitioning their registrations.
        notify_attendees(db, event, user, "event_cancelled")
        if staff:
            # The organizer is also informed even if not registered as GOING.
            if find_registration(db, event.id, event.organizer_id) is None or find_registration(db, event.id, event.organizer_id).status != 'GOING':
                notify(db, event.organizer_id, user.id, 'event_cancelled', event.id)
            db.add(AdminAudit(actor_id=user.id, target_id=event.organizer_id, action='event_moderated',
                changes={'event_id': event.id, 'reason': body.reason}))
        now = datetime.now(UTC)
        event.status = "CANCELLED"
        event.cancelled_at = now
        event.cancellation_reason = body.reason if body else None
        event.updated_at = now
        for registration in db.scalars(select(EventParticipant).where(
            EventParticipant.event_id == event.id,
            EventParticipant.status == "GOING",
        )):
            registration.status = "CANCELLED"
            registration.updated_at = now
        # Keep the event and its cover for history and notification links.

    db.flush()
    result = managed_response(db, event, user)
    db.commit()
    return result


@router.get("/{event_id}/participants", response_model=ParticipantList)
def list_participants(
    event_id: EventId, db: DbSession, user: CurrentUser,
    status: ParticipantStatus = "GOING",
    page: Annotated[int, Query(ge=1, le=1000000)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ParticipantList:
    event = db.scalar(select(Event).join(User, Event.organizer_id == User.id).where(
        Event.id == event_id, User.is_active.is_(True),
    ))
    if event is None:
        raise HTTPException(404, "Event not found.")
    require_organizer(event, user)

    stmt = select(EventParticipant, User).join(User, EventParticipant.user_id == User.id).where(
        EventParticipant.event_id == event.id, EventParticipant.status == status,
    )
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    offset = (page - 1) * limit
    rows = db.execute(stmt.order_by(EventParticipant.created_at, EventParticipant.id)
                      .offset(offset).limit(limit)).all()
    items = [ParticipantRead(
        user_id=member.id, public_id=member.public_id, username=member.username,
        avatar_url=member.avatar_url, status=registration.status,
        created_at=registration.created_at, updated_at=registration.updated_at,
    ) for registration, member in rows]
    return ParticipantList(items=items, total=total, page=page, limit=limit,
                           has_more=offset + len(items) < total)


@router.delete(
    "/{event_id}/participants/{user_id}", status_code=204,
    dependencies=[Depends(require_trusted_origin)],
)
def remove_participant(
    event_id: EventId, user_id: UserId, db: DbSession, user: CurrentUser,
) -> Response:
    event = lock_event(db, event_id)
    require_organizer(event, user)
    registration = find_registration(db, event.id, user_id)
    if registration is not None and registration.status == "REMOVED":
        db.commit()
        return Response(status_code=204)
    require_open_event(event)
    if registration is None or registration.status != "GOING":
        raise HTTPException(404, "Confirmed registration not found.")

    registration.status = "REMOVED"
    registration.updated_at = datetime.now(UTC)
    notify(db, user_id, user.id, "event_removed", event.id)
    db.commit()
    return Response(status_code=204)
