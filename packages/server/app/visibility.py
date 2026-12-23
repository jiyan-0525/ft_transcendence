"""One read predicate for the friends-only feed and its attached media."""
from sqlalchemy import and_, exists, or_, select
from app.models import Community, CommunityMember, Friendship, Post, User


def post_read_condition(viewer_id: int):
    friendship = exists().where(or_(
        and_(Friendship.user_a_id == viewer_id, Friendship.user_b_id == Post.author_id),
        and_(Friendship.user_b_id == viewer_id, Friendship.user_a_id == Post.author_id),
    ))
    active_author = exists().where(
        User.id == Post.author_id, User.is_active.is_(True),
    ).correlate(Post)
    # A community post needs the viewer's ACTIVE membership of a live community.
    # Friendship with the author never grants it.
    community_member = (
        select(CommunityMember.id)
        .join(Community, Community.id == CommunityMember.community_id)
        .where(
            CommunityMember.community_id == Post.community_id,
            CommunityMember.user_id == viewer_id,
            CommunityMember.status == "ACTIVE",
            Community.archived_at.is_(None),
        )
        .correlate(Post)
        .exists()
    )
    personal = and_(Post.community_id.is_(None), or_(Post.author_id == viewer_id, friendship))
    in_community = and_(Post.community_id.is_not(None), community_member)
    return and_(active_author, or_(personal, in_community))
