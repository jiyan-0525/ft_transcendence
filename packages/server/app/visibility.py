"""One read predicate for the friends-only feed and its attached media."""
from sqlalchemy import and_, exists, or_
from app.models import Friendship, Post


def post_read_condition(viewer_id: int):
    friendship = exists().where(or_(
        and_(Friendship.user_a_id == viewer_id, Friendship.user_b_id == Post.author_id),
        and_(Friendship.user_b_id == viewer_id, Friendship.user_a_id == Post.author_id),
    ))
    return or_(Post.author_id == viewer_id, friendship)
