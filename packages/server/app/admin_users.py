"""Account retention policy: logical deletion, never a private-chat override."""
from datetime import UTC, datetime
from sqlalchemy import delete, or_, select, update
from app.account_security import invalidate_tokens, revoke_sessions, serialize_event_registration
from app.models import Event, EventParticipant, FriendRequest, Friendship, PostLike
from app.notifications import notify


def logically_delete(db, target, actor):
    serialize_event_registration(db, target.id)
    now = datetime.now(UTC)
    target.is_active = False
    target.deleted_at = now
    revoke_sessions(db, target.id)
    invalidate_tokens(db, target.id)
    # Retain message history and authored content. Normal reads already require
    # an active author; friendships/likes do not need historical retention.
    db.execute(delete(Friendship).where(or_(Friendship.user_a_id == target.id, Friendship.user_b_id == target.id)))
    db.execute(update(FriendRequest).where(FriendRequest.status == 'PENDING', or_(
        FriendRequest.requester_id == target.id, FriendRequest.addressee_id == target.id)).values(status='REJECTED'))
    db.execute(delete(PostLike).where(PostLike.user_id == target.id))
    # Lock parent events before changing registrations, just like RSVP. This
    # includes joined events so releasing a place cannot race a capacity write.
    joined = select(EventParticipant.event_id).where(EventParticipant.user_id == target.id, EventParticipant.status == 'GOING')
    events = list(db.scalars(select(Event).where(or_(Event.organizer_id == target.id, Event.id.in_(joined)))
        .order_by(Event.id).with_for_update()))
    for event in events:
        if event.organizer_id == target.id and event.status == 'SCHEDULED' and event.starts_at > now:
            registrations = list(db.scalars(select(EventParticipant).where(
                EventParticipant.event_id == event.id, EventParticipant.status == 'GOING')))
            for registration in registrations:
                notify(db, registration.user_id, actor.id, 'event_cancelled', event.id)
                registration.status = 'CANCELLED'; registration.updated_at = now
            event.status = 'CANCELLED'; event.cancelled_at = now
            event.cancellation_reason = 'Organizer account deleted.'; event.updated_at = now
        elif event.starts_at > now:
            db.execute(update(EventParticipant).where(EventParticipant.event_id == event.id,
                EventParticipant.user_id == target.id, EventParticipant.status == 'GOING')
                .values(status='CANCELLED', updated_at=now))
    # Communities keep a usable owner (contract section 2).
    from app.communities import release_deleted_account
    release_deleted_account(db, target.id, actor.id)
