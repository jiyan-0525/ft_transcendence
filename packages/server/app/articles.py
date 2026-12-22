from datetime import datetime, UTC
import re
from secrets import token_hex
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import select

from app.auth import DbSession, get_current_user, require_trusted_origin
from app.comment_counts import comment_counts
from app.media_lifecycle import bind_media, release_media, storage_lock
from app.models import Article, MediaFile, User
from app.permissions import require_owner, require_role

router = APIRouter(prefix="/api/articles", tags=["articles"])
CurrentUser = Annotated[User, Depends(get_current_user)]

ArticleTitle = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
ArticleSummary = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
ArticleBody = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20000)]

SLUG_NON_ALNUM = re.compile(r"[^a-z0-9]+")


class ArticleCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: ArticleTitle
    summary: ArticleSummary = ""
    body_markdown: ArticleBody
    tags: list[str] = Field(default_factory=list, max_length=10)
    cover_media_id: int | None = None
    publish: bool = False


class ArticleUpdateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: ArticleTitle | None = None
    summary: ArticleSummary | None = None
    body_markdown: ArticleBody | None = None
    tags: list[str] | None = Field(default=None, max_length=10)
    cover_media_id: int | None = None


class ArticleResponse(BaseModel):
    id: int
    slug: str
    author_id: int
    author_username: str
    author_avatar_url: str | None
    title: str
    summary: str
    body_markdown: str
    tags: list[str]
    cover_media_id: int | None
    cover_url: str | None
    is_draft: bool
    published_at: datetime | None
    created_at: datetime
    updated_at: datetime
    comment_count: int = 0


def normalize_tags(raw_tags: list[str]) -> str:
    seen: list[str] = []
    for item in raw_tags:
        tag = item.strip().lower()[:32]
        if tag and tag not in seen:
            seen.append(tag)
    return ",".join(seen[:10])


def split_tags(raw: str) -> list[str]:
    return [t for t in raw.split(",") if t] if raw else []


def make_unique_slug(db: DbSession, title: str) -> str:
    base = SLUG_NON_ALNUM.sub("-", title.lower()).strip("-")[:80] or "article"
    candidate = base
    if db.scalar(select(Article.id).where(Article.slug == candidate)) is None:
        return candidate
    for _ in range(5):
        candidate = f"{base}-{token_hex(3)}"
        if db.scalar(select(Article.id).where(Article.slug == candidate)) is None:
            return candidate
    return f"{base}-{token_hex(6)}"


def bind_owned_cover(db: DbSession, user: User, media_id: int | None) -> int | None:
    if media_id is None:
        return None
    media = db.get(MediaFile, media_id)
    if media is None or media.owner_id != user.id:
        raise HTTPException(404, "Image not found.")
    bind_media(db, media)
    return media.id


def article_response(article: Article, author: User, db: DbSession,
                     *, comment_count: int | None = None) -> ArticleResponse:
    return ArticleResponse(
        id=article.id,
        comment_count=comment_count if comment_count is not None else comment_counts(db, "article", [article.id]).get(article.id, 0),
        slug=article.slug,
        author_id=article.author_id,
        author_username=author.username,
        author_avatar_url=author.avatar_url,
        title=article.title,
        summary=article.summary,
        body_markdown=article.body_markdown,
        tags=split_tags(article.tags),
        cover_media_id=article.cover_media_id,
        cover_url=f"/api/media/{article.cover_media_id}" if article.cover_media_id else None,
        is_draft=article.published_at is None,
        published_at=article.published_at,
        created_at=article.created_at,
        updated_at=article.updated_at,
    )


def find_article(db: DbSession, article_id: int) -> Article:
    article = db.get(Article, article_id)
    if article is None:
        raise HTTPException(404, "Article not found.")
    return article


@router.get("")
def list_articles(
    db: DbSession,
    user: CurrentUser,
    scope: Literal["published", "mine"] = "published",
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
) -> list[ArticleResponse]:
    stmt = select(Article, User).join(User, Article.author_id == User.id)
    if scope == "mine":
        stmt = stmt.where(Article.author_id == user.id).order_by(
            Article.updated_at.desc(), Article.id.desc()
        )
    else:
        stmt = stmt.where(
            Article.published_at.is_not(None), User.is_active.is_(True)
        ).order_by(Article.published_at.desc(), Article.id.desc())
    rows = db.execute(stmt.limit(limit)).all()
    counts = comment_counts(db, "article", [article.id for article, _ in rows])
    return [article_response(article, author, db, comment_count=counts.get(article.id, 0))
            for article, author in rows]


@router.get("/{slug_or_id}")
def read_article(slug_or_id: str, db: DbSession, user: CurrentUser) -> ArticleResponse:
    # Resolve exact slug first; fall back to positive 32-bit integer ID only when in PostgreSQL INTEGER range.
    base = select(Article, User).join(User, Article.author_id == User.id).where(User.is_active.is_(True))
    row = db.execute(base.where(Article.slug == slug_or_id)).first()
    if row is None and slug_or_id.isascii() and slug_or_id.isdecimal():
        if len(slug_or_id) <= 10 and 0 < int(slug_or_id) <= 2_147_483_647:
            row = db.execute(base.where(Article.id == int(slug_or_id))).first()
    if row is None:
        raise HTTPException(404, "Article not found.")
    article, author = row
    if article.published_at is None and article.author_id != user.id:
        raise HTTPException(404, "Article not found.")
    return article_response(article, author, db)


@router.post("", status_code=201, dependencies=[Depends(require_trusted_origin)])
def create_article(
    body: ArticleCreateInput, db: DbSession, user: CurrentUser
) -> ArticleResponse:
    storage_lock(db)
    cover_id = bind_owned_cover(db, user, body.cover_media_id)
    article = Article(
        author_id=user.id,
        slug=make_unique_slug(db, body.title),
        title=body.title,
        summary=body.summary,
        body_markdown=body.body_markdown,
        tags=normalize_tags(body.tags),
        cover_media_id=cover_id,
        published_at=datetime.now(UTC) if body.publish else None,
    )
    db.add(article)
    db.commit()
    db.refresh(article)
    return article_response(article, user, db)


@router.patch("/{article_id}", dependencies=[Depends(require_trusted_origin)])
def update_article(
    article_id: int, body: ArticleUpdateInput, db: DbSession, user: CurrentUser
) -> ArticleResponse:
    storage_lock(db)
    article = find_article(db, article_id)
    require_owner(user, article.author_id)

    if body.title is not None:
        article.title = body.title
    if body.summary is not None:
        article.summary = body.summary
    if body.body_markdown is not None:
        article.body_markdown = body.body_markdown
    if body.tags is not None:
        article.tags = normalize_tags(body.tags)

    if "cover_media_id" in body.model_fields_set:
        previous_id = article.cover_media_id
        new_id = bind_owned_cover(db, user, body.cover_media_id)
        article.cover_media_id = new_id
        if previous_id != new_id:
            release_media(db, previous_id)

    article.updated_at = datetime.now(UTC)
    db.commit()
    db.refresh(article)
    return article_response(article, user, db)


@router.post("/{article_id}/publish", dependencies=[Depends(require_trusted_origin)])
def publish_article(
    article_id: int, db: DbSession, user: CurrentUser
) -> ArticleResponse:
    article = find_article(db, article_id)
    require_owner(user, article.author_id)
    if article.published_at is None:
        article.published_at = datetime.now(UTC)
        article.updated_at = datetime.now(UTC)
        db.commit()
        db.refresh(article)
    return article_response(article, user, db)


@router.delete(
    "/{article_id}", status_code=204, dependencies=[Depends(require_trusted_origin)]
)
def delete_article(article_id: int, db: DbSession, user: CurrentUser) -> None:
    storage_lock(db)
    article = find_article(db, article_id)
    if user.id != article.author_id:
        require_role(user, "MODERATOR", "ADMIN")
    previous_id = article.cover_media_id
    from app.permissions import audit_content_removal
    audit_content_removal(db, user, article.author_id, "article", article.id)
    db.delete(article)
    release_media(db, previous_id)
    db.commit()
