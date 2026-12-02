from datetime import datetime

from sqlalchemy import (
    Boolean,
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


class User(Base):
    __tablename__ = "users"

    __table_args__ = (
        CheckConstraint(
            "role IN ('USER', 'MODERATOR', 'ADMIN')",
            name="ck_users_role",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    username: Mapped[str] = mapped_column(String(50), unique=True)
    password_hash: Mapped[str] = mapped_column(Text)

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


class Post(Base):
    __tablename__ = "posts"
    __table_args__ = (Index("ix_posts_created_at_id", "created_at", "id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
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
    # When the request was created.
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
    # Unique ID for each friendship.
    id: Mapped[int] = mapped_column(primary_key=True)
    #Deleted automatically if one of the ids is is deleted(CASCADE)
    user_a_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    user_b_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    # When the two users became friends (set automatically by the database).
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
    storage_key: Mapped[str] = mapped_column(String(64), unique=True)
    content_type: Mapped[str] = mapped_column(String(32))
    size_bytes: Mapped[int] = mapped_column()
    width: Mapped[int] = mapped_column()
    height: Mapped[int] = mapped_column()
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
