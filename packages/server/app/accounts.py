from typing import Annotated
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, EmailStr, Field, SecretStr, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from app.auth import COOKIE_NAME, DbSession, get_current_user, require_trusted_origin
from app.account_security import allow_request, consume_token, invalidate_tokens, issue_token, lock_user, revoke_sessions
from app.config import settings
from app.mailer import MailDeliveryError, deliver_safely
from app.models import User
from app.schemas import RegisterRequest
from app.security import hash_password, verify_password

router = APIRouter(prefix='/api/auth', tags=['account security'], dependencies=[Depends(require_trusted_origin)])
CurrentUser = Annotated[User, Depends(get_current_user)]
GENERIC_MESSAGE = {'message': 'If an eligible account exists, an email will arrive shortly. Check spam or try again later.'}

class Input(BaseModel):
    model_config = ConfigDict(extra='forbid')

class EmailInput(Input):
    email: EmailStr = Field(max_length=254)
    @field_validator('email')
    @classmethod
    def normalize_email(cls, value): return value.lower()

class TokenInput(Input):
    token: str = Field(min_length=20, max_length=256)

class PasswordInput(Input):
    new_password: SecretStr = Field(min_length=8, max_length=128)
    @field_validator('new_password')
    @classmethod
    def strength(cls, value): return RegisterRequest.validate_password(value)

class ResetInput(PasswordInput, TokenInput):
    pass

class ChangePasswordInput(PasswordInput):
    current_password: SecretStr = Field(min_length=1, max_length=128)

class ChangeEmailInput(EmailInput):
    current_password: SecretStr = Field(min_length=1, max_length=128)


def signed_out() -> Response:
    response = Response(status_code=204, headers={'Cache-Control': 'no-store'})
    response.delete_cookie(COOKIE_NAME, path='/', httponly=True, secure=settings.app_env == 'production', samesite='lax')
    return response


def credential_user(db: DbSession, viewer: User, password: SecretStr) -> User:
    if not allow_request(db, 'credential_change', str(viewer.id), cooldown=0, maximum=10, window=900):
        raise HTTPException(429, 'Too many attempts. Try later.')
    user = lock_user(db, viewer.id)
    if not verify_password(password.get_secret_value(), user.password_hash):
        raise HTTPException(403, 'Current password is incorrect.')
    return user


@router.post('/verification-email', status_code=202)
def resend_verification(body: EmailInput, db: DbSession, tasks: BackgroundTasks):
    return send_account_link(body, db, 'verify', tasks)


@router.post('/forgot-password', status_code=202)
def forgot_password(body: EmailInput, db: DbSession, tasks: BackgroundTasks):
    return send_account_link(body, db, 'reset', tasks)


def send_account_link(body: EmailInput, db: DbSession, purpose: str, tasks: BackgroundTasks):
    if not allow_request(db, purpose, str(body.email)):
        return GENERIC_MESSAGE
    user = db.scalar(select(User).where(User.email == body.email))
    if user and user.is_active and (user.email_verified == (purpose == 'reset')):
        user = lock_user(db, user.id)
        # Recheck after acquiring the lock: another request may have verified it.
        if user.email_verified == (purpose == 'reset'):
            try:
                message = issue_token(db, user, purpose, deliver=False)
                db.commit()
                tasks.add_task(deliver_safely, *message)
            except MailDeliveryError:
                db.rollback()
    return GENERIC_MESSAGE


@router.post('/verify-email', status_code=204)
def verify_email(body: TokenInput, db: DbSession):
    user, _ = consume_token(db, body.token, 'verify')
    user.email_verified = True
    invalidate_tokens(db, user.id, 'verify')
    db.commit()
    return Response(status_code=204, headers={'Cache-Control': 'no-store'})


@router.post('/reset-password', status_code=204)
def reset_password(body: ResetInput, db: DbSession):
    user, _ = consume_token(db, body.token, 'reset')
    user.password_hash = hash_password(body.new_password.get_secret_value())
    # A completed reset proves mailbox control and sets a known password, so
    # password login becomes usable (OAuth-only accounts start with it off).
    user.password_login_enabled = True
    invalidate_tokens(db, user.id)
    revoke_sessions(db, user.id)
    db.commit()
    return signed_out()


@router.post('/change-password', status_code=204)
def change_password(body: ChangePasswordInput, db: DbSession, viewer: CurrentUser):
    user = credential_user(db, viewer, body.current_password)
    if verify_password(body.new_password.get_secret_value(), user.password_hash):
        raise HTTPException(422, 'Choose a different password.')
    user.password_hash = hash_password(body.new_password.get_secret_value())
    invalidate_tokens(db, user.id)
    revoke_sessions(db, user.id)
    db.commit()
    return signed_out()


@router.post('/change-email', status_code=202)
def request_email_change(body: ChangeEmailInput, db: DbSession, viewer: CurrentUser):
    user = credential_user(db, viewer, body.current_password)
    if body.email == user.email:
        raise HTTPException(422, 'Enter a different email address.')
    if db.scalar(select(User.id).where(User.email == body.email)):
        raise HTTPException(409, 'This email is already in use.')
    if not allow_request_after_password(db, user):
        raise HTTPException(429, 'Please wait before requesting another email change.')
    try:
        issue_token(db, user, 'email_change', str(body.email))
        db.commit()
    except MailDeliveryError as exc:
        db.rollback()
        raise HTTPException(503, 'Email delivery is unavailable. Your email has not changed.') from exc
    return {'message': 'Check the new email address to confirm. Your current email stays active until confirmation.'}


def allow_request_after_password(db: DbSession, user: User) -> bool:
    # Per-user lock already serializes requests; use latest token for cooldown.
    from datetime import UTC, datetime, timedelta
    from app.models import AccountToken
    latest = db.scalar(select(AccountToken).where(AccountToken.user_id == user.id,
        AccountToken.purpose == 'email_change').order_by(AccountToken.id.desc()).limit(1))
    return latest is None or latest.expires_at - timedelta(minutes=settings.reset_minutes) <= datetime.now(UTC) - timedelta(seconds=60)


@router.post('/confirm-email-change', status_code=204)
def confirm_email_change(body: TokenInput, db: DbSession):
    user, token = consume_token(db, body.token, 'email_change')
    try:
        user.email = token.target_email
        user.email_verified = True
        invalidate_tokens(db, user.id)
        revoke_sessions(db, user.id)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, 'This email is no longer available. Request another change.') from exc
    return signed_out()
