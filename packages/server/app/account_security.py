"""Shared account token, locking, revocation and database-backed throttling."""
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from secrets import token_urlsafe
from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session
from app import mailer
from app.config import settings
from app.models import AccountLimit, AccountToken, AuthSession, User


def lock_user(db: Session, user_id: int) -> User:
    user = db.scalar(select(User).where(User.id == user_id).with_for_update().execution_options(populate_existing=True))
    if user is None or not user.is_active:
        raise HTTPException(401, 'Authentication required.')
    return user


def allow_request(db: Session, scope: str, key: str, *, cooldown: int = 60, maximum: int = 5, window: int = 3600) -> bool:
    now = datetime.now(UTC)
    bucket = sha256(f'{scope}:{key.lower()}'.encode()).hexdigest()
    db.execute(insert(AccountLimit).values(bucket=bucket, window_start=now, last_attempt=now, attempts=0).on_conflict_do_nothing())
    row = db.get(AccountLimit, bucket, with_for_update=True, populate_existing=True)
    if now - row.window_start >= timedelta(seconds=window):
        row.window_start = now; row.attempts = 0
    allowed = row.attempts < maximum and (row.attempts == 0 or now - row.last_attempt >= timedelta(seconds=cooldown))
    if allowed:
        row.attempts += 1; row.last_attempt = now
    # Persist throttles even if the following action/password check fails.
    db.commit()
    return allowed


def revoke_sessions(db: Session, user_id: int):
    db.execute(update(AuthSession).where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC)))


def invalidate_tokens(db: Session, user_id: int, purpose: str | None = None):
    query = update(AccountToken).where(AccountToken.user_id == user_id, AccountToken.used_at.is_(None))
    if purpose:
        query = query.where(AccountToken.purpose == purpose)
    db.execute(query.values(used_at=datetime.now(UTC)))


def issue_token(db: Session, user: User, purpose: str, target_email: str | None = None, *, deliver: bool = True):
    token = token_urlsafe(32)
    email = target_email or user.email
    duration = timedelta(hours=settings.verification_hours) if purpose == 'verify' else timedelta(minutes=settings.reset_minutes)
    invalidate_tokens(db, user.id, purpose)
    db.add(AccountToken(user_id=user.id, token_hash=sha256(token.encode()).hexdigest(),
        purpose=purpose, target_email=email, expires_at=datetime.now(UTC) + duration))
    paths = {'verify': 'verify-email', 'reset': 'reset-password', 'email_change': 'confirm-email-change'}
    subjects = {'verify': 'Verify your email', 'reset': 'Reset your password', 'email_change': 'Confirm your new email'}
    link = mailer.action_link(paths[purpose], token)
    db.flush()
    # Delivery failure rolls back the user/token changes. Resend endpoints are
    # intentionally generic. Raw token exists in email only, not the database.
    body = f'{subjects[purpose]}\n\nOpen this link and confirm:\n{link}\n\nThis link expires and can be used once. If you did not request it, ignore this email.'
    if deliver:
        mailer.deliver_email(email, subjects[purpose], body)
    return email, subjects[purpose], body


def consume_token(db: Session, token: str, purpose: str) -> tuple[User, AccountToken]:
    digest = sha256(token.encode()).hexdigest()
    candidate = db.scalar(select(AccountToken).where(AccountToken.token_hash == digest))
    if candidate is None:
        raise HTTPException(400, 'This link is invalid or expired. Request a new one.')
    # Always lock user before token, matching password/email mutation lock order.
    user = lock_user(db, candidate.user_id)
    row = db.get(AccountToken, candidate.id, with_for_update=True, populate_existing=True)
    if row.purpose != purpose or row.used_at is not None or row.expires_at <= datetime.now(UTC):
        raise HTTPException(400, 'This link is invalid or expired. Request a new one.')
    if purpose != 'email_change' and row.target_email != user.email:
        raise HTTPException(400, 'This link is invalid or expired. Request a new one.')
    row.used_at = datetime.now(UTC)
    return user, row


def serialize_event_registration(db: Session, user_id: int) -> None:
    """RSVP and account deletion share this lock before touching event rows.

    If RSVP wins, deletion subsequently releases that registration. If deletion
    wins, the fresh active-state check prevents an in-flight RSVP creating one.
    """
    from sqlalchemy import text
    db.execute(text('SELECT pg_advisory_xact_lock(73421030, :user_id)'), {'user_id': user_id})
    if not db.scalar(select(User.is_active).where(User.id == user_id)):
        raise HTTPException(401, 'Authentication required.')
