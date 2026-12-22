from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import select

from app.auth import DbSession, get_current_user, require_trusted_origin
from app.models import Article, Comment, Post, User
from app.permissions import audit_content_removal, owns_live_community, require_community_writer, require_role
from app.posts import find_readable_post
from app.notifications import notify

router = APIRouter(prefix="/api", tags=["comments"])
CurrentUser = Annotated[User, Depends(get_current_user)]
ResourceId = Annotated[int, Path(ge=1, le=2147483647)]
AfterId = Annotated[int | None, Query(ge=1, le=2147483647)]
CommentBody = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class CommentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    body: CommentBody


class CommentResponse(BaseModel):
    id: int
    post_id: int | None
    article_id: int | None
    author_id: int
    author_username: str
    body: str
    created_at: datetime


def comment_response(comment: Comment, username: str) -> CommentResponse:
    return CommentResponse(
        id=comment.id, post_id=comment.post_id, article_id=comment.article_id, author_id=comment.author_id,
        author_username=username, body=comment.body, created_at=comment.created_at,
    )


def find_published_article(db: DbSession, article_id: int, *, lock: bool = False) -> Article:
    stmt = select(Article).join(User, Article.author_id == User.id).where(
        Article.id == article_id, Article.published_at.is_not(None), User.is_active.is_(True),
    )
    if lock:
        stmt = stmt.with_for_update(of=Article).execution_options(populate_existing=True)
    article = db.scalar(stmt)
    if article is None:
        raise HTTPException(404, "Article not found.")
    return article


def comment_page(db: DbSession, column, target_id: int, after: int | None, limit: int) -> list[CommentResponse]:
    stmt = select(Comment, User.username).join(User, Comment.author_id == User.id).where(
        column == target_id, User.is_active.is_(True),
    )
    if after is not None:
        # IDs are positions, not access tokens. Keeping the parent filter and
        # comparing IDs also lets pagination continue after a cursor is deleted.
        stmt = stmt.where(Comment.id > after)
    rows = db.execute(stmt.order_by(Comment.id.asc()).limit(limit))
    return [comment_response(comment, username) for comment, username in rows]


@router.get("/posts/{post_id}/comments")
def list_comments(
    post_id: ResourceId,
    db: DbSession,
    user: CurrentUser,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    after: AfterId = None,
) -> list[CommentResponse]:
    find_readable_post(db, post_id, user.id)
    return comment_page(db, Comment.post_id, post_id, after, limit)


@router.post("/posts/{post_id}/comments", status_code=201, dependencies=[Depends(require_trusted_origin)])
def create_comment(post_id: ResourceId, body: CommentInput, db: DbSession, user: CurrentUser) -> CommentResponse:
    post = find_readable_post(db, post_id, user.id)
    if post.community_id is not None:
        require_community_writer(db, post.community_id, user)
    comment = Comment(post_id=post_id, author_id=user.id, body=body.body)
    db.add(comment)
    db.flush()
    post = db.get(Post, post_id)
    notify(db, post.author_id, user.id, "post_commented", post_id)
    db.commit()
    db.refresh(comment)
    return comment_response(comment, user.username)


@router.get("/articles/{article_id}/comments")
def list_article_comments(
    article_id: ResourceId, db: DbSession, user: CurrentUser,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    after: AfterId = None,
) -> list[CommentResponse]:
    find_published_article(db, article_id)
    return comment_page(db, Comment.article_id, article_id, after, limit)


@router.post("/articles/{article_id}/comments", status_code=201, dependencies=[Depends(require_trusted_origin)])
def create_article_comment(
    article_id: ResourceId, body: CommentInput, db: DbSession, user: CurrentUser,
) -> CommentResponse:
    article = find_published_article(db, article_id, lock=True)
    comment = Comment(article_id=article.id, author_id=user.id, body=body.body)
    db.add(comment)
    db.flush()
    notify(db, article.author_id, user.id, "article_commented", article.id)
    db.commit()
    db.refresh(comment)
    return comment_response(comment, user.username)


@router.delete("/comments/{comment_id}", status_code=204, dependencies=[Depends(require_trusted_origin)])
def delete_comment(comment_id: ResourceId, db: DbSession, user: CurrentUser) -> None:
    comment = db.get(Comment, comment_id)
    if comment is None:
        raise HTTPException(404, "Comment not found.")
    post = db.get(Post, comment.post_id) if comment.post_id is not None else None
    owns_community = (
        post is not None and post.community_id is not None
        and owns_live_community(db, post.community_id, user.id)
    )
    if user.id != comment.author_id and not owns_community:
        require_role(user, "MODERATOR", "ADMIN")
    if user.role not in ("MODERATOR", "ADMIN"):
        if comment.article_id is not None:
            find_published_article(db, comment.article_id)
        else:
            find_readable_post(db, comment.post_id, user.id)
    audit_content_removal(db, user, comment.author_id, "comment", comment.id)
    db.delete(comment)
    db.commit()
