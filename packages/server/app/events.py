from datetime import datetime, UTC
from typing import Annotated, Literal

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Path,
    Query,
    Response,
)
from sqlalchemy import select, func

from app.account_security import serialize_event_registration
from app.auth import (
    DbSession,
    get_current_user,
    require_trusted_origin,
)
from app.event_schemas import EventCreate, EventRead, EventList
from app.media_lifecycle import bind_media, storage_lock
from app.models import Event, MediaFile, User, EventParticipant


router = APIRouter(prefix="/api/events", tags=["events"])

CurrentUser = Annotated[User, Depends(get_current_user)]


def bind_owned_cover(
    db: DbSession,
    user: User,
    media_id: int | None,
) -> int | None:
    if media_id is None:
        return None

    media = db.get(MediaFile, media_id)

    if media is None or media.owner_id != user.id:
        raise HTTPException(404, "Image not found.")

    bind_media(db, media)
    return media.id


def event_responses(
    db: DbSession,
    rows: list[tuple[Event, User]],
    viewer: User,
) -> list[EventRead]:
    if not rows:
        return []

    event_ids = [event.id for event, _ in rows]

    counts = dict(
        db.execute(
            select(
                EventParticipant.event_id,
                func.count(EventParticipant.id),
            )
            .where(
                EventParticipant.event_id.in_(event_ids),
                EventParticipant.status == "GOING",
            )
            .group_by(EventParticipant.event_id)
        ).all()
    )

    my_statuses = dict(
        db.execute(
            select(
                EventParticipant.event_id,
                EventParticipant.status,
            ).where(
                EventParticipant.event_id.in_(event_ids),
                EventParticipant.user_id == viewer.id,
            )
        ).all()
    )

    now = datetime.now(UTC)
    results = []

    for event, organizer in rows:
        confirmed_count = counts.get(event.id, 0)
        my_status = my_statuses.get(event.id)

        if event.status == "CANCELLED":
            blocked_reason = "EVENT_CANCELLED"
        elif event.starts_at <= now:
            blocked_reason = "EVENT_STARTED"
        elif my_status == "GOING":
            blocked_reason = "ALREADY_REGISTERED"
        elif my_status == "REMOVED":
            blocked_reason = "REMOVED_BY_ORGANIZER"
        elif confirmed_count >= event.capacity:
            blocked_reason = "EVENT_FULL"
        else:
            blocked_reason = None

        results.append(
            EventRead(
                id=event.id,
                organizer_id=organizer.id,
                organizer_username=organizer.username,
                organizer_avatar_url=organizer.avatar_url,
                title=event.title,
                description=event.description,
                location=event.location,
                starts_at=event.starts_at,
                ends_at=event.ends_at,
                capacity=event.capacity,
                status=event.status,
                cover_media_id=event.cover_media_id,
                cover_url=(
                    f"/api/media/{event.cover_media_id}"
                    if event.cover_media_id is not None
                    else None
                ),
                cancellation_reason=event.cancellation_reason,
                cancelled_at=event.cancelled_at,
                created_at=event.created_at,
                updated_at=event.updated_at,
                confirmed_count=confirmed_count,
                remaining_places=event.capacity - confirmed_count,
                is_organizer=event.organizer_id == viewer.id,
                my_rsvp_status=my_status,
                can_rsvp=blocked_reason is None,
                rsvp_blocked_reason=blocked_reason,
            )
        )

    return results



@router.post(
    "",
    status_code=201,
    response_model=EventRead,
    dependencies=[Depends(require_trusted_origin)],
)
def create_event(
    body: EventCreate,
    db: DbSession,
    user: CurrentUser,
) -> EventRead:
    if body.starts_at <= datetime.now(UTC):
        raise HTTPException(
            422,
            "starts_at must be in the future.",
        )

    cover_id = None

    if body.cover_media_id is not None:
        storage_lock(db)
        cover_id = bind_owned_cover(
            db,
            user,
            body.cover_media_id,
        )

    event = Event(
        organizer_id=user.id,
        title=body.title,
        description=body.description,
        location=body.location,
        starts_at=body.starts_at,
        ends_at=body.ends_at,
        capacity=body.capacity,
        cover_media_id=cover_id,
    )

    db.add(event)
    db.flush()
    db.refresh(event)

    # Validate the response before committing the transaction.
    result = event_responses(db, [(event, user)], user)[0]

    db.commit()
    return result


@router.get("", response_model=EventList)
def list_events(
    db: DbSession,
    user: CurrentUser,
    scope: Literal["all", "organized", "registered"] = "all",
    status: Literal["SCHEDULED", "CANCELLED"] | None = None,
    page: Annotated[int, Query(ge=1, le=1000000)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> EventList:
    stmt = (
        select(Event, User)
        .join(User, Event.organizer_id == User.id)
        .where(User.is_active.is_(True))
    )

    if scope == "organized":
        stmt = stmt.where(Event.organizer_id == user.id)

    elif scope == "registered":
        registration_exists = (
            select(EventParticipant.id)
            .where(
                EventParticipant.event_id == Event.id,
                EventParticipant.user_id == user.id,
            )
            .exists()
        )
        stmt = stmt.where(registration_exists)

    if status is not None:
        stmt = stmt.where(Event.status == status)

    total = db.scalar(
        select(func.count()).select_from(stmt.subquery())
    )

    offset = (page - 1) * limit

    paginated = (
        stmt
        .order_by(Event.starts_at.asc(), Event.id.asc())
        .offset(offset)
        .limit(limit)
    )

    rows = [
        (event, organizer)
        for event, organizer in db.execute(paginated)
    ]

    return EventList(
        items=event_responses(db, rows, user),
        total=total,
        page=page,
        limit=limit,
        has_more=offset + len(rows) < total,
    )


@router.get("/{event_id}", response_model=EventRead)
def read_event(
    event_id: Annotated[int, Path(ge=1, le=2147483647)],
    db: DbSession,
    user: CurrentUser,
) -> EventRead:
    row = db.execute(
        select(Event, User)
        .join(User, Event.organizer_id == User.id)
        .where(
            Event.id == event_id,
            User.is_active.is_(True),
        )
    ).first()

    if row is None:
        raise HTTPException(404, "Event not found.")

    event, organizer = row

    return event_responses(
        db,
        [(event, organizer)],
        user,
    )[0]

# handle race conditions when multiple users try to RSVP at the same time
def lock_event(db: DbSession, event_id: int) -> Event:
    event = db.scalar(
        select(Event)
        .join(User, Event.organizer_id == User.id)
        .where(
            Event.id == event_id,
            User.is_active.is_(True),
        )
        .with_for_update(of=Event)
        .execution_options(populate_existing=True)
    )

    if event is None:
        raise HTTPException(404, "Event not found.")

    return event


def require_open_event(event: Event) -> None:
    if event.status == "CANCELLED":
        raise HTTPException(409, "Event has been cancelled.")

    if event.starts_at <= datetime.now(UTC):
        raise HTTPException(409, "Event has already started.")


def find_registration(
    db: DbSession,
    event_id: int,
    user_id: int,
) -> EventParticipant | None:
    return db.scalar(
        select(EventParticipant)
        .where(
            EventParticipant.event_id == event_id,
            EventParticipant.user_id == user_id,
        )
        .execution_options(populate_existing=True)
    )


def confirmed_count(db: DbSession, event_id: int) -> int:
    return db.scalar(
        select(func.count(EventParticipant.id)).where(
            EventParticipant.event_id == event_id,
            EventParticipant.status == "GOING",
        )
    )


@router.post(
    "/{event_id}/rsvp",
    status_code=201,
    response_model=EventRead,
    dependencies=[Depends(require_trusted_origin)],
)
def rsvp_event(
    event_id: Annotated[int, Path(ge=1, le=2147483647)],
    response: Response,
    db: DbSession,
    user: CurrentUser,
) -> EventRead:
    serialize_event_registration(db, user.id)
    event = lock_event(db, event_id)
    require_open_event(event)

    registration = find_registration(db, event.id, user.id)

    if registration is not None and registration.status == "REMOVED":
        raise HTTPException(
            403,
            "You were removed from this event by the organizer.",
        )

    if registration is not None and registration.status == "GOING":
        # Repeated requests must not consume another place.
        response.status_code = 200
    else:
        if confirmed_count(db, event.id) >= event.capacity:
            raise HTTPException(409, "Event is full.")

        if registration is None:
            registration = EventParticipant(
                event_id=event.id,
                user_id=user.id,
                status="GOING",
            )
            db.add(registration)
        else:
            # Reuse a withdrawn registration rather than inserting another.
            registration.status = "GOING"
            registration.updated_at = datetime.now(UTC)

    db.flush()

    organizer = db.get(User, event.organizer_id)
    result = event_responses(db, [(event, organizer)], user)[0]

    db.commit()
    return result


@router.delete(
    "/{event_id}/rsvp",
    status_code=204,
    dependencies=[Depends(require_trusted_origin)],
)
def withdraw_rsvp(
    event_id: Annotated[int, Path(ge=1, le=2147483647)],
    db: DbSession,
    user: CurrentUser,
) -> Response:
    serialize_event_registration(db, user.id)
    event = lock_event(db, event_id)
    registration = find_registration(db, event.id, user.id)

    # Repeated withdrawal is harmless.
    # In particular, do not erase a REMOVED status.
    if registration is None or registration.status != "GOING":
        db.commit()
        return Response(status_code=204)

    require_open_event(event)

    registration.status = "CANCELLED"
    registration.updated_at = datetime.now(UTC)

    db.commit()
    return Response(status_code=204)