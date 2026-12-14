from datetime import datetime
from typing import Annotated, Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)


EventTitle = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=200,
    ),
]

EventDescription = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=10000,
    ),
]

EventLocation = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=200,
    ),
]

PositiveId = Annotated[
    int,
    Field(strict=True, ge=1, le=2147483647),
]

EventStatus = Literal["SCHEDULED", "CANCELLED"]
ParticipantStatus = Literal["GOING", "CANCELLED", "REMOVED"]

RsvpBlockedReason = Literal[
    "EVENT_CANCELLED",
    "EVENT_STARTED",
    "ALREADY_REGISTERED",
    "REMOVED_BY_ORGANIZER",
    "EVENT_FULL",
]


class EventCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: EventTitle
    description: EventDescription
    location: EventLocation

    starts_at: AwareDatetime
    ends_at: AwareDatetime

    capacity: Annotated[
        int,
        Field(strict=True, ge=1, le=100000),
    ]

    cover_media_id: PositiveId | None = None

    @model_validator(mode="after")
    def validate_time_order(self) -> "EventCreate":
        if self.ends_at <= self.starts_at:
            raise ValueError("ends_at must be later than starts_at")
        return self


class EventRead(BaseModel):
    id: int

    organizer_id: int
    organizer_username: str
    organizer_avatar_url: str | None

    title: str
    description: str
    location: str

    starts_at: AwareDatetime
    ends_at: AwareDatetime
    capacity: int
    status: EventStatus

    cover_media_id: int | None
    cover_url: str | None

    cancellation_reason: str | None
    cancelled_at: datetime | None

    created_at: datetime
    updated_at: datetime

    confirmed_count: int
    remaining_places: int

    is_organizer: bool
    my_rsvp_status: ParticipantStatus | None

    can_rsvp: bool
    rsvp_blocked_reason: RsvpBlockedReason | None


class EventList(BaseModel):
    items: list[EventRead]
    total: int
    page: int
    limit: int
    has_more: bool