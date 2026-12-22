from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, StringConstraints, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy import func

from app.auth import DbSession, get_current_user, require_trusted_origin
from app.comment_counts import comment_counts
from app.models import Post, User, MediaFile, PostLike
from app.notifications import notify
from app.permissions import require_community_writer, require_owner, require_role
from app.visibility import post_read_condition
from app.media_lifecycle import storage_lock, bind_media, release_media

router = APIRouter(prefix="/api/posts", tags=["posts"])
CurrentUser = Annotated[User, Depends(get_current_user)]
PostBody = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]


class PostInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    body: PostBody = ""
    media_ids: list[int] | None = Field(default=None, max_length=1)


class PostCreate(PostInput):
    community_id: int | None = Field(default=None, ge=1, le=2147483647)


class PostResponse(BaseModel):
    id: int
    author_id: int
    author_username: str
    body: str
    created_at: datetime
    author_avatar_url: str | None
    media: list[dict]
    like_count: int = 0
    liked_by_me: bool = False
    comment_count: int = 0
    community_id: int | None = None


def post_response(post: Post, author: User, db: DbSession, viewer_id: int | None = None,
                  *, comment_count: int | None = None) -> PostResponse:
    media = db.get(MediaFile, post.media_id) if post.media_id else None
    return PostResponse(
        id=post.id, author_id=post.author_id, author_username=author.username,
        comment_count=comment_count if comment_count is not None else comment_counts(db, "post", [post.id]).get(post.id, 0),
        body=post.body, created_at=post.created_at, author_avatar_url=author.avatar_url,
        like_count=db.scalar(select(func.count()).select_from(PostLike).where(PostLike.post_id == post.id)),
        liked_by_me=db.scalar(select(PostLike.id).where(PostLike.post_id == post.id, PostLike.user_id == (viewer_id or author.id))) is not None,
        media=[{'id': media.id, 'url': f'/api/media/{media.id}', 'content_type': media.content_type}] if media else [],
        community_id=post.community_id,
    )


def owned_media_id(body: PostInput, db: DbSession, user: User) -> int | None:
    if not body.media_ids:
        return None
    media = db.get(MediaFile, body.media_ids[0])
    if media is None or media.owner_id != user.id:
        raise HTTPException(404, 'Image not found.')
    bind_media(db, media)
    return media.id


def find_post(db: DbSession, post_id: int) -> Post:
    post = db.get(Post, post_id)
    if post is None:
        raise HTTPException(404, "Post not found.")
    return post


@router.get("")
def list_posts(
    db: DbSession,
    user: CurrentUser,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
) -> list[PostResponse]:
    rows = db.execute(
        select(Post, User)
        .join(User, Post.author_id == User.id)
        .where(post_read_condition(user.id), Post.community_id.is_(None))
        .order_by(Post.created_at.desc(), Post.id.desc())
        .limit(limit)
    ).all()
    counts = comment_counts(db, "post", [post.id for post, _ in rows])
    return [post_response(post, author, db, user.id, comment_count=counts.get(post.id, 0))
            for post, author in rows]


@router.post("", status_code=201, dependencies=[Depends(require_trusted_origin)])
def create_post(body: PostCreate, db: DbSession, user: CurrentUser) -> PostResponse:
    storage_lock(db)
    if body.community_id is not None:
        require_community_writer(db, body.community_id, user)
    media_id = owned_media_id(body, db, user)
    if not body.body and media_id is None:
        raise HTTPException(422, 'Add text or one image.')
    post = Post(author_id=user.id, body=body.body, media_id=media_id, community_id=body.community_id)
    db.add(post)
    db.commit()
    db.refresh(post)
    return post_response(post, user, db)


@router.patch("/{post_id}", dependencies=[Depends(require_trusted_origin)])
def update_post(post_id: int, body: PostInput, db: DbSession, user: CurrentUser) -> PostResponse:
    storage_lock(db)
    post = find_post(db, post_id)
    require_owner(user, post.author_id)
    if post.community_id is not None:
        # Authors must still be active members of a live community to edit.
        require_community_writer(db, post.community_id, user)
    media_id = owned_media_id(body, db, user) if body.media_ids is not None else post.media_id
    if not body.body and media_id is None:
        raise HTTPException(422, 'Add text or one image.')
    previous_id = post.media_id
    post.media_id = media_id
    post.body = body.body
    if previous_id != media_id:
        release_media(db, previous_id)
    db.commit()
    return post_response(post, user, db)


@router.delete("/{post_id}", status_code=204, dependencies=[Depends(require_trusted_origin)])
def delete_post(post_id: int, db: DbSession, user: CurrentUser) -> None:
    storage_lock(db)
    post = find_post(db, post_id)
    if post.community_id is not None and user.role not in ("MODERATOR", "ADMIN"):
        # 404 if archived, 403 if not an active member.
        community = require_community_writer(db, post.community_id, user)
        if user.id != post.author_id and user.id != community.owner_id:
            raise HTTPException(403, "Only the author or the community owner can delete this post.")
    elif user.id != post.author_id:
        require_role(user, "MODERATOR", "ADMIN")
    previous_id = post.media_id
    from app.permissions import audit_content_removal
    audit_content_removal(db, user, post.author_id, "post", post.id)
    db.delete(post)
    release_media(db, previous_id)
    db.commit()


def find_readable_post(db: DbSession, post_id: int, viewer_id: int) -> Post:
    post = db.scalar(select(Post).where(Post.id == post_id, post_read_condition(viewer_id)))
    if post is None:
        raise HTTPException(404, "Post not found.")
    return post


@router.put("/{post_id}/like", dependencies=[Depends(require_trusted_origin)])
def like_post(post_id: int, db: DbSession, user: CurrentUser) -> PostResponse:
    post = find_readable_post(db, post_id, user.id)
    if post.community_id is not None:
        # Re-check under the community lock so a removal cannot be outrun.
        require_community_writer(db, post.community_id, user)
    already = db.scalar(select(PostLike.id).where(PostLike.post_id == post_id, PostLike.user_id == user.id))
    if already is None:
        db.add(PostLike(post_id=post_id, user_id=user.id))
        notify(db, post.author_id, user.id, "post_liked", post_id)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
    return post_response(post, db.get(User, post.author_id), db, user.id)


@router.delete("/{post_id}/like", dependencies=[Depends(require_trusted_origin)])
def unlike_post(post_id: int, db: DbSession, user: CurrentUser) -> PostResponse:
    post = find_readable_post(db, post_id, user.id)
    if post.community_id is not None:
        # Re-check under the community lock so a removal cannot be outrun.
        require_community_writer(db, post.community_id, user)
    db.query(PostLike).filter(PostLike.post_id == post_id, PostLike.user_id == user.id).delete()
    db.commit()
    return post_response(post, db.get(User, post.author_id), db, user.id)
