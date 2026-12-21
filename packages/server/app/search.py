"""Unified, permission-aware search across users and published content."""
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import and_, or_, select

from app.auth import DbSession, get_current_user
from app.models import Article, Event, Listing, Post, User
from app.visibility import post_read_condition

CurrentUser = Annotated[User, Depends(get_current_user)]

router = APIRouter(prefix="/api/search", tags=["search"])

SearchType = Literal["all", "users", "posts", "articles", "events", "listings"]
SearchSort = Literal["recent", "oldest"]


class SearchResultItem(BaseModel):
    type: Literal["user", "post", "article", "event", "listing"]
    id: int
    title: str
    snippet: str
    author_username: str | None = None
    url: str
    created_at: datetime
    meta: dict = {}


class SearchResponse(BaseModel):
    items: list[SearchResultItem]
    total: int
    limit: int
    offset: int
    has_more: bool


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _truncate(text: str | None, length: int = 160) -> str:
    if not text:
        return ""
    cleaned = " ".join(text.split())
    if len(cleaned) <= length:
        return cleaned
    return cleaned[: length - 1].rstrip() + "…"


@router.get("", response_model=SearchResponse)
def search(
    db: DbSession,
    user: CurrentUser,
    q: str = Query(default="", max_length=100),
    type: SearchType = Query(default="all"),
    sort: SearchSort = Query(default="recent"),
    category: str | None = Query(default=None, max_length=32),
    status: str | None = Query(default=None, max_length=16),
    limit: int = Query(default=20, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
):
    term = q.strip()
    pattern = f"%{_escape_like(term)}%" if term else None
    results: list[SearchResultItem] = []

    if type in ("all", "users"):
        stmt = select(User).where(User.is_active.is_(True), User.deleted_at.is_(None))
        if pattern:
            stmt = stmt.where(
                or_(
                    User.username.ilike(pattern, escape="\\"),
                    User.bio.ilike(pattern, escape="\\"),
                )
            )
        for row in db.scalars(stmt).all():
            results.append(
                SearchResultItem(
                    type="user",
                    id=row.id,
                    title=row.username,
                    snippet=_truncate(row.bio),
                    author_username=row.username,
                    url=f"/profile/{row.username}",
                    created_at=row.created_at,
                    meta={"avatar_url": row.avatar_url, "public_id": row.public_id},
                )
            )

    if type in ("all", "posts"):
        stmt = (
            select(Post, User.username)
            .join(User, User.id == Post.author_id)
            .where(post_read_condition(user.id))
        )
        if pattern:
            stmt = stmt.where(
                or_(
                    Post.body.ilike(pattern, escape="\\"),
                    User.username.ilike(pattern, escape="\\"),
                )
            )
        for post, author_username in db.execute(stmt).all():
            results.append(
                SearchResultItem(
                    type="post",
                    id=post.id,
                    title=f"Post by @{author_username}",
                    snippet=_truncate(post.body),
                    author_username=author_username,
                    url=f"/posts/{post.id}",
                    created_at=post.created_at,
                    meta={"has_media": bool(post.media_id or post.image_path)},
                )
            )

    if type in ("all", "articles"):
        stmt = (
            select(Article, User.username)
            .join(User, User.id == Article.author_id)
            .where(
                Article.published_at.is_not(None),
                User.is_active.is_(True),
                User.deleted_at.is_(None),
            )
        )
        if pattern:
            stmt = stmt.where(
                or_(
                    Article.title.ilike(pattern, escape="\\"),
                    Article.summary.ilike(pattern, escape="\\"),
                    Article.body_markdown.ilike(pattern, escape="\\"),
                    Article.tags.ilike(pattern, escape="\\"),
                )
            )
        for article, author_username in db.execute(stmt).all():
            results.append(
                SearchResultItem(
                    type="article",
                    id=article.id,
                    title=article.title,
                    snippet=_truncate(article.summary or article.body_markdown),
                    author_username=author_username,
                    url=f"/blog/{article.id}",
                    created_at=article.published_at or article.created_at,
                    meta={"slug": article.slug, "tags": article.tags},
                )
            )

    if type in ("all", "events"):
        stmt = (
            select(Event, User.username)
            .join(User, User.id == Event.organizer_id)
            .where(User.is_active.is_(True), User.deleted_at.is_(None))
        )
        if status:
            stmt = stmt.where(Event.status == status)
        if pattern:
            stmt = stmt.where(
                or_(
                    Event.title.ilike(pattern, escape="\\"),
                    Event.description.ilike(pattern, escape="\\"),
                    Event.location.ilike(pattern, escape="\\"),
                )
            )
        for event, organizer_username in db.execute(stmt).all():
            results.append(
                SearchResultItem(
                    type="event",
                    id=event.id,
                    title=event.title,
                    snippet=_truncate(event.description),
                    author_username=organizer_username,
                    url=f"/events/{event.id}",
                    created_at=event.created_at,
                    meta={
                        "location": event.location,
                        "starts_at": event.starts_at.isoformat(),
                        "ends_at": event.ends_at.isoformat(),
                        "status": event.status,
                    },
                )
            )

    if type in ("all", "listings"):
        stmt = (
            select(Listing, User.username)
            .join(User, User.id == Listing.seller_id)
            .where(User.is_active.is_(True), User.deleted_at.is_(None))
        )
        if category:
            stmt = stmt.where(Listing.category == category)
        if status:
            stmt = stmt.where(Listing.status == status)
        if pattern:
            stmt = stmt.where(
                or_(
                    Listing.title.ilike(pattern, escape="\\"),
                    Listing.description.ilike(pattern, escape="\\"),
                    Listing.location.ilike(pattern, escape="\\"),
                )
            )
        for listing, seller_username in db.execute(stmt).all():
            results.append(
                SearchResultItem(
                    type="listing",
                    id=listing.id,
                    title=listing.title,
                    snippet=_truncate(listing.description),
                    author_username=seller_username,
                    url=f"/marketplace/{listing.id}",
                    created_at=listing.created_at,
                    meta={
                        "price_cents": listing.price_cents,
                        "currency": listing.currency,
                        "category": listing.category,
                        "condition": listing.condition,
                        "location": listing.location,
                        "status": listing.status,
                    },
                )
            )

    results.sort(key=lambda item: (item.created_at, item.id), reverse=(sort == "recent"))
    total = len(results)
    page = results[offset : offset + limit]
    return SearchResponse(
        items=page,
        total=total,
        limit=limit,
        offset=offset,
        has_more=(offset + limit) < total,
    )
