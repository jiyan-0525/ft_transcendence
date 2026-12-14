from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import select

from app.auth import DbSession, get_current_user, require_trusted_origin
from app.models import Comment, Post, User
from app.permissions import require_role
from app.posts import find_readable_post
from app.notifications import notify

router = APIRouter(prefix="/api", tags=["comments"])
CurrentUser = Annotated[User, Depends(get_current_user)]
CommentBody = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class CommentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    body: CommentBody


class CommentResponse(BaseModel):
    id: int
    post_id: int
    author_id: int
    author_username: str
    body: str
    created_at: datetime


def comment_response(comment: Comment, username: str) -> CommentResponse:
    return CommentResponse(
        id=comment.id, post_id=comment.post_id, author_id=comment.author_id,
        author_username=username, body=comment.body, created_at=comment.created_at,
    )


@router.get("/posts/{post_id}/comments")
def list_comments(
    post_id: int,
    db: DbSession,
    user: CurrentUser,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[CommentResponse]:
    find_readable_post(db, post_id, user.id)
    rows = db.execute(
        select(Comment, User.username)
        .join(User, Comment.author_id == User.id)
        .where(Comment.post_id == post_id, User.is_active.is_(True))
        .order_by(Comment.created_at.asc(), Comment.id.asc())
        .limit(limit)
    )
    return [comment_response(comment, username) for comment, username in rows]


@router.post("/posts/{post_id}/comments", status_code=201, dependencies=[Depends(require_trusted_origin)])
def create_comment(post_id: int, body: CommentInput, db: DbSession, user: CurrentUser) -> CommentResponse:
    find_readable_post(db, post_id, user.id)
    comment = Comment(post_id=post_id, author_id=user.id, body=body.body)
    db.add(comment)
    db.flush()
    post = db.get(Post, post_id)
    notify(db, post.author_id, user.id, "post_commented", post_id)
    db.commit()
    db.refresh(comment)
    return comment_response(comment, user.username)


@router.delete("/comments/{comment_id}", status_code=204, dependencies=[Depends(require_trusted_origin)])
def delete_comment(comment_id: int, db: DbSession, user: CurrentUser) -> None:
    comment = db.get(Comment, comment_id)
    if comment is None:
        raise HTTPException(404, "Comment not found.")
    if user.id != comment.author_id:
        require_role(user, "MODERATOR", "ADMIN")
    from app.permissions import audit_content_removal
    audit_content_removal(db, user, comment.author_id, "comment", comment.id)
    db.delete(comment)
    db.commit()
