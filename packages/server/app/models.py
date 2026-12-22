from datetime import datetime

from sqlalchemy import (
    Boolean,
    JSON,
    Index,
    CheckConstraint,
    DateTime,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.user_ids import new_public_id


class User(Base):
    __tablename__ = "users"

    __table_args__ = (
        CheckConstraint("deleted_at IS NULL OR NOT is_active", name="ck_users_deleted_inactive"),
        CheckConstraint(
            "role IN ('USER', 'MODERATOR', 'ADMIN')",
            name="ck_users_role",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    email_verified: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    password_login_enabled: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    public_id: Mapped[str] = mapped_column(String(19), unique=True, default=new_public_id)
    avatar_media_id: Mapped[int | None] = mapped_column(
        ForeignKey("media_files.id", name="fk_users_avatar_media_id", ondelete="SET NULL", use_alter=True), index=True
    )
    bio: Mapped[str | None] = mapped_column(String(500))
    # Retain columns from master/#29 for migration compatibility; new uploads
    # use avatar_media_id/media_id and the shared media store.
    avatar_path: Mapped[str | None] = mapped_column(Text)
    avatar_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    @property
    def avatar_url(self) -> str | None:
        return f"/api/media/{self.avatar_media_id}" if self.avatar_media_id else None

    email: Mapped[str] = mapped_column(String(254), unique=True)
    username: Mapped[str] = mapped_column(String(50), unique=True)
    password_hash: Mapped[str] = mapped_column(Text)

    bio: Mapped[str | None] = mapped_column(String(500))
    avatar_path: Mapped[str | None] = mapped_column(Text)
    avatar_updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )

    role: Mapped[str] = mapped_column(
        String(16),
        server_default="USER",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        server_default=text("true"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )


class AuthSession(Base):
    __tablename__ = "sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
    )
    token_hash: Mapped[str] = mapped_column(
        String(64),
        unique=True,
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        index=True,
    )
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )


class OAuthAccount(Base):
    __tablename__ = "oauth_accounts"
    __table_args__ = (
        UniqueConstraint("provider", "provider_subject", name="uq_oauth_accounts_provider_subject"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    provider: Mapped[str] = mapped_column(String(32))
    provider_subject: Mapped[str] = mapped_column(String(128))
    provider_login: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class OAuthState(Base):
    __tablename__ = "oauth_states"
    __table_args__ = (
        CheckConstraint("mode IN ('login', 'link')", name="ck_oauth_states_mode"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    state_hash: Mapped[str] = mapped_column(String(64), unique=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    mode: Mapped[str] = mapped_column(String(16))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Post(Base):
    __tablename__ = "posts"
    __table_args__ = (Index("ix_posts_created_at_id", "created_at", "id"),
        Index("ix_posts_community_created_at_id", "community_id", "created_at", "id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    media_id: Mapped[int | None] = mapped_column(ForeignKey("media_files.id", name="fk_posts_media_id", ondelete="RESTRICT"), index=True)
    community_id: Mapped[int | None] = mapped_column(
        ForeignKey("communities.id", name="fk_posts_community_id", ondelete="RESTRICT")
    )
    image_path: Mapped[str | None] = mapped_column(Text)
    body: Mapped[str] = mapped_column(String(2000))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

class FriendRequest(Base):
    __tablename__ = "friend_requests"
    __table_args__ = (
    # Rule 1: status may only be one of these three values.
        CheckConstraint(
        "status IN ('PENDING', 'ACCEPTED', 'REJECTED')",
        name="ck_friend_requests_status",
    ),
    # Rule 2: a user cannot send a friend request to themselves.
    CheckConstraint(
        "requester_id <> addressee_id",
        name="ck_friend_requests_not_self",
    ),
    # Rule 3: the same requester can only have ONE request to the same
    UniqueConstraint(
        "requester_id", "addressee_id",
        name="uq_friend_requests_pair",
    ),
)

# Unique ID for each request (auto-incrementing integer).
    id: Mapped[int] = mapped_column(primary_key=True)
    requester_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    # The user who RECEIVED the request. Same rules as above.
    addressee_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    status: Mapped[str] = mapped_column(String(16), server_default="PENDING")

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

class Friendship(Base):
    __tablename__="friendships"
    __table_args__=(
        # Rule 1: the smaller user ID must always be stored in user_a_id
        CheckConstraint(
            "user_a_id < user_b_id",
            name="ck_friendships_ordered_pair",
        ),
        # Rule 2: each pair can only appear once.
        UniqueConstraint(
            "user_a_id", "user_b_id",
            name="uq_friendships_pair"
    ),
)
    # Unique ID for each friendship (pair).
    id: Mapped[int] = mapped_column(primary_key=True)
    #Deleted automatically if one of the ids is is deleted(CASCADE)
    user_a_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    user_b_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )

    created_at: Mapped[datetime] =mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

class MediaFile(Base):
    __tablename__ = "media_files"
    __table_args__ = (
        CheckConstraint("size_bytes > 0", name="ck_media_files_size"),
        CheckConstraint("width > 0 AND height > 0", name="ck_media_files_dimensions"),
        CheckConstraint("content_type IN ('image/jpeg', 'image/png', 'image/webp')", name="ck_media_files_type"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True)
    
    # None while referenced; reset when the final domain reference is removed.
    unreferenced_since: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    storage_key: Mapped[str] = mapped_column(String(64), unique=True)
    content_type: Mapped[str] = mapped_column(String(32))
    size_bytes: Mapped[int] = mapped_column()
    width: Mapped[int] = mapped_column()
    height: Mapped[int] = mapped_column()
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

class Comment(Base):
    __tablename__ = "comments"
    __table_args__ = (
        Index("ix_comments_post_id_id", "post_id", "id"),
        Index("ix_comments_article_id_id", "article_id", "id"),
        CheckConstraint(
            "(post_id IS NOT NULL AND article_id IS NULL) OR "
            "(post_id IS NULL AND article_id IS NOT NULL)",
            name="ck_comments_one_target",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    post_id: Mapped[int | None] = mapped_column(ForeignKey("posts.id", ondelete="CASCADE"))
    article_id: Mapped[int | None] = mapped_column(ForeignKey("articles.id", ondelete="CASCADE"))
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    body: Mapped[str] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class PostLike(Base):
    __tablename__ = "post_likes"
    __table_args__ = (
        UniqueConstraint("post_id", "user_id", name="uq_post_likes_post_user"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    post_id: Mapped[int] = mapped_column(ForeignKey("posts.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
    server_default=func.now()
    )

class ConversationMember(Base):
    __tablename__ = "conversation_members"
    conversation_id: Mapped[int] = mapped_column(
        ForeignKey("conversations.id", ondelete ="CASCADE"), primary_key=True
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete = "CASCADE"), primary_key=True, index=True
    )

    last_read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (Index("ix_messages_conversation_created_id", "conversation_id", "created_at", "id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[int] = mapped_column(
        ForeignKey("conversations.id", ondelete = "CASCADE")
    )
    sender_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete = "CASCADE")
    )
    body: Mapped[str] = mapped_column(String(2000))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

class Notification(Base):
    __tablename__ = 'notifications'
    __table_args__ = (Index('ix_notifications_recipient_id_id', 'recipient_id', 'id'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    recipient_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'))
    actor_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'))
    kind: Mapped[str] = mapped_column(String(32))
    resource_id: Mapped[int] = mapped_column()
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class NotificationMute(Base):
    __tablename__ = 'notification_mutes'
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete= "CASCADE"), primary_key=True
    )
    kind: Mapped[str] = mapped_column(String(32), primary_key=True)


class AccountToken(Base):
    __tablename__ = 'account_tokens'
    __table_args__ = (CheckConstraint("purpose IN ('verify', 'reset', 'email_change')", name='ck_account_tokens_purpose'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    purpose: Mapped[str] = mapped_column(String(20))
    target_email: Mapped[str] = mapped_column(String(254))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AccountLimit(Base):
    __tablename__ = 'account_limits'
    bucket: Mapped[str] = mapped_column(String(64), primary_key=True)
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_attempt: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column()


class AdminAudit(Base):
    __tablename__ = 'admin_audit'
    id: Mapped[int] = mapped_column(primary_key=True)
    actor_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='RESTRICT'))
    target_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='RESTRICT'))
    action: Mapped[str] = mapped_column(String(32))
    changes: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

class MediaUploadWindow(Base):
    __tablename__ = "media_upload_windows"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column()


class Article(Base):
    __tablename__ = "articles"
    __table_args__ = (Index("ix_articles_published_at_id", "published_at", "id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True)
    slug: Mapped[str] = mapped_column(String(160), unique=True)
    title: Mapped[str] = mapped_column(String(200))
    summary: Mapped[str] = mapped_column(String(500), server_default="")
    body_markdown: Mapped[str] = mapped_column(Text)
    tags: Mapped[str] = mapped_column(String(300), server_default="")
    cover_media_id: Mapped[int | None] = mapped_column(
        ForeignKey("media_files.id", name="fk_articles_cover_media_id", ondelete="RESTRICT"),
        index=True,
    )
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Listing(Base):
    __tablename__ = "listings"
    __table_args__ = (
        CheckConstraint(
            "price_cents >= 0 AND price_cents <= 100000000",
            name="ck_listings_price_cents",
        ),
        CheckConstraint(
            "currency IN ('EUR', 'USD', 'GBP')",
            name="ck_listings_currency",
        ),
        CheckConstraint(
            "category IN ('electronics', 'books', 'furniture', 'clothing', 'sports', 'musical_instruments', 'other')",
            name="ck_listings_category",
        ),
        CheckConstraint(
            "condition IN ('new', 'like_new', 'good', 'fair')",
            name="ck_listings_condition",
        ),
        CheckConstraint(
            "status IN ('AVAILABLE', 'RESERVED', 'SOLD')",
            name="ck_listings_status",
        ),
        Index("ix_listings_status_category_price", "status", "category", "price_cents"),
        Index("ix_listings_created_at_id", "created_at", "id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    seller_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    title: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(String(2000))
    price_cents: Mapped[int] = mapped_column()
    currency: Mapped[str] = mapped_column(String(3), server_default="EUR")
    category: Mapped[str] = mapped_column(String(32))
    condition: Mapped[str] = mapped_column(String(16))
    location: Mapped[str | None] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(16), server_default="AVAILABLE")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class ListingMedia(Base):
    __tablename__ = "listing_media"
    __table_args__ = (
        CheckConstraint("position >= 0", name="ck_listing_media_position"),
        UniqueConstraint("listing_id", "media_id", name="uq_listing_media_pair"),
        UniqueConstraint("listing_id", "position", name="uq_listing_media_position"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    listing_id: Mapped[int] = mapped_column(
        ForeignKey("listings.id", ondelete="CASCADE"), index=True
    )
    media_id: Mapped[int] = mapped_column(
        ForeignKey("media_files.id", name="fk_listing_media_media_id", ondelete="RESTRICT"),
        index=True,
    )
    position: Mapped[int] = mapped_column()


class Share(Base):
    __tablename__ = "shares"
    __table_args__ = (
        CheckConstraint("(article_id IS NOT NULL AND event_id IS NULL) OR (article_id IS NULL AND event_id IS NOT NULL)", name="ck_shares_one_target"),
        UniqueConstraint("author_id", "article_id", name="uq_shares_author_article"),
        UniqueConstraint("author_id", "event_id", name="uq_shares_author_event"),
        Index("ix_shares_created_at_id", "created_at", "id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    article_id: Mapped[int | None] = mapped_column(ForeignKey("articles.id", ondelete="CASCADE"), index=True)
    event_id: Mapped[int | None] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    body: Mapped[str] = mapped_column(String(2000), server_default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Event(Base):
    __tablename__ = "events"
    __table_args__ = (
        CheckConstraint(
            "ends_at > starts_at",
            name="ck_events_time_order",
        ),
        CheckConstraint(
            "capacity BETWEEN 1 AND 100000",
            name="ck_events_capacity",
        ),
        CheckConstraint(
            "status IN ('SCHEDULED', 'CANCELLED')",
            name="ck_events_status",
        ),
        CheckConstraint(
            "(status = 'CANCELLED') = (cancelled_at IS NOT NULL)",
            name="ck_events_cancelled_at",
        ),
        Index("ix_events_starts_at_id", "starts_at", "id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    # use exsiting user id as foreign key
    organizer_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"),
        index=True,
    )

    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    location: Mapped[str] = mapped_column(String(200))

    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    capacity: Mapped[int] = mapped_column()

    status: Mapped[str] = mapped_column(
        String(16),
        server_default="SCHEDULED",
    )

    #referencing exsiting media, can be null when creating event
    cover_media_id: Mapped[int | None] = mapped_column(
        ForeignKey(
            "media_files.id",
            name="fk_events_cover_media_id",
            ondelete="RESTRICT",
        ),
        index=True,
    )

    cancellation_reason: Mapped[str | None] = mapped_column(String(500))
    cancelled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )


class EventParticipant(Base):
    __tablename__ = "event_participants"

    # unique member in single event
    __table_args__ = (
        UniqueConstraint(
            "event_id",
            "user_id",
            name="uq_event_participants_event_user",
        ),
        CheckConstraint(
            "status IN ('GOING', 'CANCELLED', 'REMOVED')",
            name="ck_event_participants_status",
        ),
        Index(
            "ix_event_participants_event_status",
            "event_id",
            "status",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    event_id: Mapped[int] = mapped_column(
        ForeignKey("events.id", ondelete="CASCADE"),
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
    )

    status: Mapped[str] = mapped_column(
        String(16),
        server_default="GOING",
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    
class Community(Base):
    __tablename__ = "communities"
    __table_args__ = (
        CheckConstraint("visibility = 'PUBLIC'", name="ck_communities_visibility"),
        Index("ix_communities_created_at_id", "created_at", "id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # Kept in step with the CommunityMember row that has role OWNER.
    owner_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    slug: Mapped[str] = mapped_column(String(80), unique=True)
    name: Mapped[str] = mapped_column(String(80))
    description: Mapped[str] = mapped_column(String(2000), server_default="")
    visibility: Mapped[str] = mapped_column(String(16), server_default="PUBLIC")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    # Soft delete: archived communities are hidden but their data is kept.
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CommunityMember(Base):
    __tablename__ = "community_members"
    __table_args__ = (
        UniqueConstraint("community_id", "user_id", name="uq_community_members_pair"),
        CheckConstraint("role IN ('OWNER', 'MEMBER')", name="ck_community_members_role"),
        CheckConstraint(
            "status IN ('ACTIVE', 'LEFT', 'REMOVED')", name="ck_community_members_status"
        ),
        # An owner is always an active member.
        CheckConstraint(
            "role <> 'OWNER' OR status = 'ACTIVE'", name="ck_community_members_owner_active"
        ),
        # At most one owner per community.
        Index(
            "uq_community_members_one_owner",
            "community_id",
            unique=True,
            postgresql_where=text("role = 'OWNER'"),
        ),
        Index("ix_community_members_community_status", "community_id", "status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    community_id: Mapped[int] = mapped_column(
        ForeignKey("communities.id", ondelete="CASCADE")
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[str] = mapped_column(String(16), server_default="MEMBER")
    status: Mapped[str] = mapped_column(String(16), server_default="ACTIVE")
    joined_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )