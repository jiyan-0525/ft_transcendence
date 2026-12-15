"""One read predicate for the friends-only feed and its attached media."""
from sqlalchemy import and_, exists, or_
from app.models import Friendship, Post, User


def post_read_condition(viewer_id: int):
    friendship = exists().where(or_(
        and_(Friendship.user_a_id == viewer_id, Friendship.user_b_id == Post.author_id),
        and_(Friendship.user_b_id == viewer_id, Friendship.user_a_id == Post.author_id),
    ))
    active_author = exists().where(
        User.id == Post.author_id, User.is_active.is_(True),
    ).correlate(Post)
    return and_(active_author, or_(Post.author_id == viewer_id, friendship))
