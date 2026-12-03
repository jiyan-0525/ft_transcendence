from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.auth import DbSession, get_current_user, require_trusted_origin
from app.media import PHOTO_MAX_BYTES, delete_image, image_file, image_media_type, read_image, save_image
from app.models import Post, PostLike, User
from app.permissions import require_owner, require_role

router = APIRouter(prefix="/api/posts", tags=["posts"])
CurrentUser = Annotated[User, Depends(get_current_user)]
PostBody = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class PostInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    body: PostBody


class PostResponse(BaseModel):
    id: int
    author_id: int
    author_username: str
    body: str
    image_url: str | None
    like_count: int
    liked_by_me: bool
    created_at: datetime


def post_response(post: Post, username: str, like_count: int = 0, liked_by_me: bool = False) -> PostResponse:
    return PostResponse(
        id=post.id, author_id=post.author_id, author_username=username,
        body=post.body, image_url=f"/api/posts/{post.id}/image" if post.image_path else None,
        like_count=like_count, liked_by_me=liked_by_me, created_at=post.created_at,
    )


def find_post(db: DbSession, post_id: int) -> Post:
    post = db.get(Post, post_id)
    if post is None:
        raise HTTPException(404, "Post not found.")
    return post


def like_stats(db: DbSession, post_ids: list[int], viewer_id: int) -> tuple[dict[int, int], set[int]]:
    if not post_ids:
        return {}, set()
    counts = dict(db.execute(
        select(PostLike.post_id, func.count())
        .where(PostLike.post_id.in_(post_ids))
        .group_by(PostLike.post_id)
    ).all())
    liked = set(db.scalars(
        select(PostLike.post_id).where(PostLike.post_id.in_(post_ids), PostLike.user_id == viewer_id)
    ).all())
    return counts, liked


def single_post_response(db: DbSession, post: Post, username: str, viewer: User) -> PostResponse:
    counts, liked = like_stats(db, [post.id], viewer.id)
    return post_response(post, username, counts.get(post.id, 0), post.id in liked)


def author_username(db: DbSession, post: Post) -> str:
    return db.scalar(select(User.username).where(User.id == post.author_id))


@router.get("")
def list_posts(
    db: DbSession,
    user: CurrentUser,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
) -> list[PostResponse]:
    rows = db.execute(
        select(Post, User.username)
        .join(User, Post.author_id == User.id)
        .order_by(Post.created_at.desc(), Post.id.desc())
        .limit(limit)
    ).all()
    counts, liked = like_stats(db, [post.id for post, _ in rows], user.id)
    return [
        post_response(post, username, counts.get(post.id, 0), post.id in liked)
        for post, username in rows
    ]


@router.post("", status_code=201, dependencies=[Depends(require_trusted_origin)])
def create_post(body: PostInput, db: DbSession, user: CurrentUser) -> PostResponse:
    post = Post(author_id=user.id, body=body.body)
    db.add(post)
    db.commit()
    db.refresh(post)
    return single_post_response(db, post, user.username, user)


@router.post("/photo", status_code=201, dependencies=[Depends(require_trusted_origin)])
def create_photo_post(
    db: DbSession,
    user: CurrentUser,
    file: Annotated[UploadFile, File()],
    body: Annotated[str, Form(max_length=2000)] = "",
) -> PostResponse:
    data, mime = read_image(file, PHOTO_MAX_BYTES)
    image_path = save_image("posts", data, mime)
    post = Post(author_id=user.id, body=body.strip(), image_path=image_path)
    db.add(post)
    db.commit()
    db.refresh(post)
    return single_post_response(db, post, user.username, user)


@router.get("/{post_id}/image")
def get_post_image(post_id: int, db: DbSession, user: CurrentUser) -> FileResponse:
    post = find_post(db, post_id)
    if not post.image_path or not image_file(post.image_path).is_file():
        raise HTTPException(404, "This post has no image.")
    return FileResponse(image_file(post.image_path), media_type=image_media_type(post.image_path))


@router.put("/{post_id}/like", dependencies=[Depends(require_trusted_origin)])
def like_post(post_id: int, db: DbSession, user: CurrentUser) -> PostResponse:
    post = find_post(db, post_id)
    already = db.scalar(select(PostLike.id).where(PostLike.post_id == post_id, PostLike.user_id == user.id))
    if already is None:
        db.add(PostLike(post_id=post_id, user_id=user.id))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
    return single_post_response(db, post, author_username(db, post), user)


@router.delete("/{post_id}/like", dependencies=[Depends(require_trusted_origin)])
def unlike_post(post_id: int, db: DbSession, user: CurrentUser) -> PostResponse:
    post = find_post(db, post_id)
    db.query(PostLike).filter(PostLike.post_id == post_id, PostLike.user_id == user.id).delete()
    db.commit()
    return single_post_response(db, post, author_username(db, post), user)


@router.patch("/{post_id}", dependencies=[Depends(require_trusted_origin)])
def update_post(post_id: int, body: PostInput, db: DbSession, user: CurrentUser) -> PostResponse:
    post = find_post(db, post_id)
    require_owner(user, post.author_id)
    post.body = body.body
    db.commit()
    return single_post_response(db, post, user.username, user)


@router.delete("/{post_id}", status_code=204, dependencies=[Depends(require_trusted_origin)])
def delete_post(post_id: int, db: DbSession, user: CurrentUser) -> None:
    post = find_post(db, post_id)
    if user.id != post.author_id:
        require_role(user, "MODERATOR", "ADMIN")
    image_path = post.image_path
    db.delete(post)
    db.commit()
    delete_image(image_path)
