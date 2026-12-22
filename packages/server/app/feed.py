"""Permission-filtered timelines and live share references; no copied content."""
import base64
import binascii
from datetime import datetime
import hashlib
import json
from types import SimpleNamespace
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import and_, case, exists, func, literal, or_, select, tuple_, union_all

from app.auth import DbSession, get_current_user, require_trusted_origin
from app.comment_counts import comment_counts
from app.feed_schemas import (
    ContentFilter, ProfileFriend, ProfileFriendsPage, PublicUser, ShareCreate,
    TargetPreview, TimelineItem, TimelinePage,
)
from app.friends import find_friendship
from app.models import Article, Event, Friendship, MediaFile, Post, PostLike, Share, User
from app.posts import PostResponse, find_readable_post, post_response
from app.visibility import post_read_condition

router = APIRouter(prefix="/api", tags=["feed-profile"])
CurrentUser = Annotated[User, Depends(get_current_user)]
ResourceId = Annotated[int, Path(ge=1, le=2147483647)]
KINDS = {0: "POST", 1: "SHARE", 2: "ARTICLE", 3: "EVENT"}


def public_user(user: User) -> PublicUser:
    return PublicUser(id=user.id, public_id=user.public_id, username=user.username, avatar_url=user.avatar_url)


def actor_condition(viewer_id: int, actor):
    friends = exists().where(or_(
        and_(Friendship.user_a_id == viewer_id, Friendship.user_b_id == actor),
        and_(Friendship.user_b_id == viewer_id, Friendship.user_a_id == actor),
    ))
    return or_(actor == viewer_id, friends)


def active_owner(owner_id, correlate_table):
    return exists().where(User.id == owner_id, User.is_active.is_(True)).correlate(correlate_table)


def article_visible():
    return and_(Article.published_at.is_not(None), active_owner(Article.author_id, Article))


def event_visible():
    return active_owner(Event.organizer_id, Event)


def share_visible(viewer_id: int):
    article = exists().where(Article.id == Share.article_id, article_visible()).correlate(Share)
    event = exists().where(Event.id == Share.event_id, event_visible()).correlate(Share)
    return and_(actor_condition(viewer_id, Share.author_id),
                active_owner(Share.author_id, Share), or_(article, event))


class Cursor(BaseModel):
    model_config = ConfigDict(extra="forbid")
    v: Literal[1]
    t: AwareDatetime
    k: Annotated[int, Field(strict=True, ge=0, le=3)]
    id: Annotated[int, Field(strict=True, ge=1, le=2147483647)]
    context: str


def context_key(viewer_id: int, profile_id: int | None, content_type: str, scope: str) -> str:
    raw = json.dumps([viewer_id, profile_id, content_type, scope], separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()[:24]


def decode_cursor(raw: str, context: str) -> Cursor:
    try:
        payload = base64.b64decode(raw + "=" * (-len(raw) % 4), altchars=b"-_", validate=True)
        cursor = Cursor.model_validate_json(payload)
        if cursor.context != context:
            raise ValueError("Cursor belongs to a different query")
        return cursor
    except (ValueError, ValidationError, binascii.Error, UnicodeError) as exc:
        raise HTTPException(422, "Invalid cursor for this query.") from exc


def encode_cursor(row, context: str) -> str:
    cursor = Cursor(v=1, t=row.created_at, k=row.kind, id=row.id, context=context)
    return base64.urlsafe_b64encode(cursor.model_dump_json().encode()).decode().rstrip("=")


def article_preview(article: Article, users: dict[int, User], comment_count: int = 0) -> TargetPreview:
    return TargetPreview(type="ARTICLE", id=article.id, author=public_user(users[article.author_id]),
                         title=article.title, summary=article.summary, url=f"/blog/{article.slug}",
                         cover_url=f"/api/media/{article.cover_media_id}" if article.cover_media_id else None,
                         status="PUBLISHED", comment_count=comment_count)


def event_preview(event: Event, users: dict[int, User]) -> TargetPreview:
    return TargetPreview(type="EVENT", id=event.id, author=public_user(users[event.organizer_id]),
                         title=event.title, summary=event.description[:500], url=f"/events/{event.id}",
                         cover_url=f"/api/media/{event.cover_media_id}" if event.cover_media_id else None,
                         status=event.status, starts_at=event.starts_at, ends_at=event.ends_at, location=event.location)


def hydrate(db: DbSession, rows, viewer_id: int) -> list[TimelineItem]:
    """Batch fetch a bounded page, then recheck resource access before serializing."""
    ids = {kind: [row.id for row in rows if row.kind == kind] for kind in KINDS}
    posts = {p.id: p for p in db.scalars(select(Post).where(
        Post.id.in_(ids[0]), post_read_condition(viewer_id)))}
    shares = {s.id: s for s in db.scalars(select(Share).where(
        Share.id.in_(ids[1]), share_visible(viewer_id)))}
    article_ids = set(ids[2]) | {s.article_id for s in shares.values() if s.article_id is not None}
    event_ids = set(ids[3]) | {s.event_id for s in shares.values() if s.event_id is not None}
    articles = {a.id: a for a in db.scalars(select(Article).where(Article.id.in_(article_ids), article_visible()))}
    events = {e.id: e for e in db.scalars(select(Event).where(Event.id.in_(event_ids), event_visible()))}
    user_ids = ({r.author_id for r in rows} | {a.author_id for a in articles.values()}
                | {e.organizer_id for e in events.values()})
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_(user_ids), User.is_active.is_(True)))}
    media_ids = {p.media_id for p in posts.values() if p.media_id is not None}
    media = {m.id: m for m in db.scalars(select(MediaFile).where(MediaFile.id.in_(media_ids)))}
    counts = dict(db.execute(select(PostLike.post_id, func.count()).where(
        PostLike.post_id.in_(posts)).group_by(PostLike.post_id)).all())
    liked = set(db.scalars(select(PostLike.post_id).where(
        PostLike.post_id.in_(posts), PostLike.user_id == viewer_id)))
    post_comments = comment_counts(db, "post", list(posts))
    article_comments = comment_counts(db, "article", list(articles))
    result = []
    for row in rows:
        author = users.get(row.author_id)
        if author is None:
            continue
        kind = KINDS[row.kind]
        item = TimelineItem(key=f"{kind.lower()}:{row.id}", kind=kind, id=row.id,
                            author=public_user(author), created_at=row.created_at, body="")
        if row.kind == 0:
            post = posts.get(row.id)
            if post is None:
                continue
            image = media.get(post.media_id)
            item.body = post.body
            item.post = PostResponse(id=post.id, author_id=author.id, author_username=author.username,
                author_avatar_url=author.avatar_url, body=post.body, created_at=post.created_at,
                like_count=counts.get(post.id, 0), liked_by_me=post.id in liked,
                comment_count=post_comments.get(post.id, 0),
                media=[{"id": image.id, "url": f"/api/media/{image.id}", "content_type": image.content_type}] if image else [])
        else:
            share = shares.get(row.id) if row.kind == 1 else None
            if row.kind == 1 and share is None:
                continue
            article = articles.get(share.article_id if share else row.id) if row.kind in (1, 2) else None
            event = events.get(share.event_id if share else row.id) if row.kind in (1, 3) else None
            if article is not None and article.author_id in users:
                item.target = article_preview(article, users, article_comments.get(article.id, 0))
            elif event is not None and event.organizer_id in users:
                item.target = event_preview(event, users)
            else:
                continue
            item.body = share.body if share else ""
        result.append(item)
    return result


def timeline(
    db: DbSession, viewer_id: int, profile_id: int | None,
    content_type: ContentFilter, scope: str, limit: int, before: str | None,
) -> TimelinePage:
    def branch(model, kind, timestamp, actor, condition):
        stmt = select(literal(kind).label("kind"), model.id.label("id"),
                      timestamp.label("created_at"), actor.label("author_id")).where(condition)
        return stmt.where(actor == profile_id) if profile_id is not None else stmt

    branches = []
    if content_type in ("all", "post"):
        branches.append(branch(Post, 0, Post.created_at, Post.author_id,
                               and_(post_read_condition(viewer_id), Post.community_id.is_(None))))
    if content_type in ("all", "share", "article", "event"):
        condition = share_visible(viewer_id)
        if content_type == "article":
            condition = and_(condition, Share.article_id.is_not(None))
        elif content_type == "event":
            condition = and_(condition, Share.event_id.is_not(None))
        branches.append(branch(Share, 1, Share.created_at, Share.author_id, condition))
    if profile_id is not None:
        if content_type in ("all", "article"):
            branches.append(branch(Article, 2, Article.published_at, Article.author_id, article_visible()))
        if content_type in ("all", "event"):
            branches.append(branch(Event, 3, Event.created_at, Event.organizer_id, event_visible()))
    items = union_all(*branches).subquery()
    stmt = select(items)
    context = context_key(viewer_id, profile_id, content_type, scope)
    if before:
        cursor = decode_cursor(before, context)
        stmt = stmt.where(tuple_(items.c.created_at, items.c.kind, items.c.id) < tuple_(cursor.t, cursor.k, cursor.id))
    selected = db.execute(stmt.order_by(items.c.created_at.desc(), items.c.kind.desc(), items.c.id.desc())
                          .limit(limit + 1)).all()
    has_more = len(selected) > limit
    rows = selected[:limit]
    return TimelinePage(items=hydrate(db, rows, viewer_id), has_more=has_more,
                        next_cursor=encode_cursor(rows[-1], context) if has_more else None)


@router.get("/feed", response_model=TimelinePage)
def read_feed(
    db: DbSession, user: CurrentUser,
    scope: Literal["all", "friends"] = "all", type: ContentFilter = "all",
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    before: Annotated[str | None, Query(min_length=1, max_length=1024)] = None,
) -> TimelinePage:
    return timeline(db, user.id, None, type, scope, limit, before)


@router.get("/users/{user_id}/content", response_model=TimelinePage)
def profile_content(
    user_id: ResourceId, db: DbSession, user: CurrentUser, type: ContentFilter = "all",
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    before: Annotated[str | None, Query(min_length=1, max_length=1024)] = None,
) -> TimelinePage:
    target = db.get(User, user_id)
    if target is None or not target.is_active:
        raise HTTPException(404, "User not found.")
    return timeline(db, user.id, user_id, type, "profile", limit, before)


@router.get("/posts/{post_id}", response_model=PostResponse)
def read_post(post_id: ResourceId, db: DbSession, user: CurrentUser) -> PostResponse:
    post = find_readable_post(db, post_id, user.id)
    return post_response(post, db.get(User, post.author_id), db, user.id)


@router.get("/users/{user_id}/friends", response_model=ProfileFriendsPage)
def profile_friends(
    user_id: ResourceId, db: DbSession, user: CurrentUser,
    page: Annotated[int, Query(ge=1, le=1000000)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ProfileFriendsPage:
    target = db.get(User, user_id)
    if target is None or not target.is_active:
        raise HTTPException(404, "User not found.")
    if user.id != user_id and find_friendship(db, user.id, user_id) is None:
        raise HTTPException(403, "Only this user and their friends can view the friends list.")
    other_id = case((Friendship.user_a_id == user_id, Friendship.user_b_id), else_=Friendship.user_a_id)
    stmt = select(User, Friendship.created_at).join(Friendship, User.id == other_id).where(
        or_(Friendship.user_a_id == user_id, Friendship.user_b_id == user_id), User.is_active.is_(True))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.execute(stmt.order_by(Friendship.created_at.desc(), Friendship.id.desc())
                      .offset((page-1)*limit).limit(limit)).all()
    return ProfileFriendsPage(items=[ProfileFriend(**public_user(member).model_dump(), since=since)
        for member, since in rows], total=total, page=page, limit=limit, has_more=page*limit < total)


def target_model(kind: str):
    return Article if kind == "ARTICLE" else Event


@router.post("/shares", status_code=201, response_model=TimelineItem,
             dependencies=[Depends(require_trusted_origin)])
def create_share(body: ShareCreate, response: Response, db: DbSession, user: CurrentUser) -> TimelineItem:
    model = target_model(body.target_type)
    condition = article_visible() if model is Article else event_visible()
    target = db.scalar(select(model).where(model.id == body.target_id, condition)
                       .with_for_update(of=model).execution_options(populate_existing=True))
    if target is None:
        raise HTTPException(404, "Share target not found.")
    if model is Event and target.status == "CANCELLED":
        raise HTTPException(409, "Cannot create a new share of a cancelled event.")
    column = Share.article_id if model is Article else Share.event_id
    existing = db.scalar(select(Share).where(Share.author_id == user.id, column == target.id))
    if existing is not None:
        if existing.body != body.body:
            raise HTTPException(409, "Already shared. Remove the existing share before changing its text.")
        share = existing
        response.status_code = 200
    else:
        share = Share(author_id=user.id, body=body.body,
                      article_id=target.id if model is Article else None,
                      event_id=target.id if model is Event else None)
        db.add(share)
        db.flush()
        db.refresh(share)
    row = SimpleNamespace(kind=1, id=share.id, author_id=user.id, created_at=share.created_at)
    rendered = hydrate(db, [row], user.id)
    if not rendered:
        raise HTTPException(404, "Share target not found.")
    result = rendered[0]
    db.commit()
    return result


@router.delete("/shares/{share_id}", status_code=204, dependencies=[Depends(require_trusted_origin)])
def remove_share(share_id: ResourceId, db: DbSession, user: CurrentUser) -> Response:
    share = db.get(Share, share_id)
    if share is None:
        return Response(status_code=204)
    if share.author_id != user.id:
        raise HTTPException(403, "Only the sharer can remove this share.")
    model = Article if share.article_id is not None else Event
    source_id = share.article_id if model is Article else share.event_id
    db.scalar(select(model).where(model.id == source_id).with_for_update(of=model))
    current = db.scalar(select(Share).where(Share.id == share_id).with_for_update()
                        .execution_options(populate_existing=True))
    if current is not None:
        db.delete(current)
    db.commit()
    return Response(status_code=204)
