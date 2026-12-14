"""Organizer-only event management contracts; no database migration required."""
from datetime import datetime
from typing import Annotated

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator
from pydantic import StringConstraints

from app.event_schemas import (
    EventDescription, EventLocation, EventTitle, ParticipantStatus, PositiveId,
)


class EventUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: EventTitle | None = None
    description: EventDescription | None = None
    location: EventLocation | None = None
    starts_at: AwareDatetime | None = None
    ends_at: AwareDatetime | None = None
    capacity: Annotated[int, Field(strict=True, ge=1, le=100000)] | None = None
    cover_media_id: PositiveId | None = None

    @model_validator(mode="after")
    def require_changes(self) -> "EventUpdate":
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update.")
        for field in self.model_fields_set - {"cover_media_id"}:
            if getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null.")
        return self


class EventCancel(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None


class ParticipantRead(BaseModel):
    user_id: int
    public_id: str
    username: str
    avatar_url: str | None
    status: ParticipantStatus
    created_at: datetime
    updated_at: datetime


class ParticipantList(BaseModel):
    items: list[ParticipantRead]
    total: int
    page: int
    limit: int
    has_more: bool
