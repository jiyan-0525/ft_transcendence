"""Count the same active-author comments exposed by normal comment reads."""
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Comment, User


def comment_counts(
    db: Session, target: Literal["post", "article"], ids: list[int],
) -> dict[int, int]:
    if not ids:
        return {}
    column = Comment.post_id if target == "post" else Comment.article_id
    return dict(db.execute(
        select(column, func.count(Comment.id))
        .join(User, Comment.author_id == User.id)
        .where(column.in_(ids), User.is_active.is_(True))
        .group_by(column)
    ).all())
