from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.posts import PostResponse

PositiveId = Annotated[int, Field(strict=True, ge=1, le=2147483647)]
ContentFilter = Literal["all", "post", "article", "event", "share"]


class ShareCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_type: Literal["ARTICLE", "EVENT"]
    target_id: PositiveId
    body: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] = ""


class PublicUser(BaseModel):
    id: int
    public_id: str
    username: str
    avatar_url: str | None


class TargetPreview(BaseModel):
    type: Literal["ARTICLE", "EVENT"]
    id: int
    author: PublicUser
    title: str
    summary: str
    url: str
    cover_url: str | None
    status: Literal["PUBLISHED", "SCHEDULED", "CANCELLED"]
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    location: str | None = None
    comment_count: int | None = None


class TimelineItem(BaseModel):
    key: str
    kind: Literal["POST", "SHARE", "ARTICLE", "EVENT"]
    id: int
    author: PublicUser
    created_at: datetime
    body: str
    post: PostResponse | None = None
    target: TargetPreview | None = None


class TimelinePage(BaseModel):
    items: list[TimelineItem]
    next_cursor: str | None
    has_more: bool


class ProfileFriend(PublicUser):
    since: datetime


class ProfileFriendsPage(BaseModel):
    items: list[ProfileFriend]
    total: int
    page: int
    limit: int
    has_more: bool
