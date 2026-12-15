"""GitHub OAuth sign-in and account linking.

Browser navigation errors redirect to the frontend with a stable
``oauth_error`` code. The session cookie carries authentication back, and a
short-lived ``oauth_state`` cookie binds each callback to the browser that
started the flow (the DB state row stays authoritative for mode/user).
"""

import re
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from secrets import compare_digest, token_urlsafe
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Cookie, Depends, HTTPException, Query, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.account_security import allow_request
from app.auth import COOKIE_NAME, DbSession, get_current_user, issue_session, require_trusted_origin
from app.config import settings
from app.models import OAuthAccount, OAuthState, User
from app.security import hash_password

router = APIRouter(prefix="/api/auth/oauth", tags=["oauth"])

PROVIDER = "github"
STATE_TTL = timedelta(minutes=10)
STATE_COOKIE_NAME = "oauth_state"
STATE_COOKIE_PATH = "/api/auth/oauth"


class ProviderError(Exception):
    """Any GitHub-side failure; callers turn this into a generic redirect."""


def _configured() -> bool:
    secret = settings.github_client_secret
    return bool(
        settings.github_client_id
        and secret
        and secret.get_secret_value().strip()
    )


def _redirect_uri() -> str:
    if settings.github_redirect_uri:
        return settings.github_redirect_uri
    base = settings.public_app_url.rstrip("/")
    return f"{base}/api/auth/oauth/{PROVIDER}/callback"


def _authorize_url(state: str) -> str:
    params = {
        "client_id": settings.github_client_id,
        "redirect_uri": _redirect_uri(),
        "scope": "read:user user:email",
        "state": state,
    }
    return f"https://github.com/login/oauth/authorize?{urlencode(params)}"


def _set_state_cookie(response: Response, state: str) -> None:
    # Lax (not Strict) so the cookie survives GitHub's cross-site redirect
    # back to the callback; it only ever scopes this one flow.
    response.set_cookie(
        STATE_COOKIE_NAME,
        state,
        max_age=int(STATE_TTL.total_seconds()),
        path=STATE_COOKIE_PATH,
        httponly=True,
        secure=settings.app_env == "production",
        samesite="lax",
    )


def _clear_state_cookie(response: Response) -> None:
    response.set_cookie(
        STATE_COOKIE_NAME,
        "",
        max_age=0,
        path=STATE_COOKIE_PATH,
        httponly=True,
        secure=settings.app_env == "production",
        samesite="lax",
    )


def _frontend_redirect(
    path: str, *, clear_state_cookie: bool = False, **params: str
) -> RedirectResponse:
    url = f"{settings.public_app_url.rstrip('/')}{path}"
    if params:
        url = f"{url}?{urlencode(params)}"
    response = RedirectResponse(url, status_code=302)
    response.headers["Cache-Control"] = "no-store"
    if clear_state_cookie:
        _clear_state_cookie(response)
    return response


def _issue_state(db: Session, mode: str, user_id: int | None = None) -> str:
    state = token_urlsafe(32)
    db.add(
        OAuthState(
            state_hash=sha256(state.encode()).hexdigest(),
            user_id=user_id,
            mode=mode,
            expires_at=datetime.now(UTC) + STATE_TTL,
        )
    )
    db.flush()
    return state


def _lookup_state(db: Session, state: str | None) -> OAuthState | None:
    """Return the live state row for ``state`` without burning it yet."""
    if not state:
        return None
    row = db.scalar(
        select(OAuthState).where(
            OAuthState.state_hash == sha256(state.encode()).hexdigest()
        )
    )
    if row is None or row.used_at is not None or row.expires_at <= datetime.now(UTC):
        return None
    return row


def _burn_state(db: Session, row: OAuthState) -> None:
    """Mark a state used; the caller commits so the burn persists."""
    row.used_at = datetime.now(UTC)
    db.flush()


def _is_linking_user(db: Session, token: str | None, row: OAuthState) -> bool:
    if row.mode != "link" or row.user_id is None:
        return False
    try:
        return get_current_user(db, token).id == row.user_id
    except HTTPException:
        return False


@router.get("/{provider}/start")
def start(
    provider: str,
    request: Request,
    db: DbSession,
    mode: str = Query(default="login"),
    token: str | None = Cookie(default=None, alias=COOKIE_NAME),
):
    if provider != PROVIDER:
        raise HTTPException(404, "Not found.")
    if mode not in ("login", "link"):
        raise HTTPException(422, "Invalid mode.")
    if not _configured():
        return _frontend_redirect("/login", oauth_error="not_configured")

    user_id: int | None = None
    rate_key = request.client.host if request.client else "unknown"
    if mode == "link":
        try:
            user_id = get_current_user(db, token).id
        except HTTPException:
            return _frontend_redirect("/login")
        rate_key = str(user_id)

    if not allow_request(db, "oauth_start", rate_key, cooldown=0, maximum=30, window=900):
        return _frontend_redirect("/login", oauth_error="provider_error")

    state = _issue_state(db, mode, user_id)
    db.commit()
    response = RedirectResponse(_authorize_url(state), status_code=302)
    response.headers["Cache-Control"] = "no-store"
    _set_state_cookie(response, state)
    return response


def _exchange_code(code: str) -> str:
    secret = settings.github_client_secret
    if not code or not settings.github_client_id or not secret:
        raise ProviderError("OAuth is not configured.")
    try:
        response = httpx.post(
            "https://github.com/login/oauth/access_token",
            data={
                "client_id": settings.github_client_id,
                "client_secret": secret.get_secret_value(),
                "code": code,
                "redirect_uri": _redirect_uri(),
            },
            headers={"Accept": "application/json"},
            timeout=10,
        )
    except httpx.HTTPError as exc:
        raise ProviderError("Token exchange failed.") from exc
    if response.status_code != 200:
        raise ProviderError("Token exchange failed.")
    try:
        payload = response.json()
    except ValueError as exc:
        raise ProviderError("Token exchange failed.") from exc
    # GitHub answers HTTP 200 with an "error" field for a bad/expired code.
    token = payload.get("access_token") if isinstance(payload, dict) else None
    if not token or payload.get("error"):
        raise ProviderError("Token exchange failed.")
    return str(token)


def _github_json(path: str, token: str):
    try:
        response = httpx.get(
            f"https://api.github.com{path}",
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "ft-transcendence",
            },
            timeout=10,
        )
    except httpx.HTTPError as exc:
        raise ProviderError("GitHub request failed.") from exc
    if response.status_code != 200:
        raise ProviderError("GitHub request failed.")
    try:
        return response.json()
    except ValueError as exc:
        raise ProviderError("GitHub request failed.") from exc


def _fetch_github_user(token: str) -> dict:
    payload = _github_json("/user", token)
    if not isinstance(payload, dict) or "id" not in payload or not payload.get("login"):
        raise ProviderError("GitHub user lookup failed.")
    email = payload.get("email")
    return {
        "id": str(payload["id"]),
        "login": str(payload["login"]),
        "email": email.lower() if isinstance(email, str) else None,
    }


def _fetch_github_emails(token: str) -> list[dict]:
    payload = _github_json("/user/emails", token)
    if not isinstance(payload, list):
        raise ProviderError("GitHub email lookup failed.")
    emails = []
    for item in payload:
        if isinstance(item, dict) and isinstance(item.get("email"), str):
            emails.append(
                {
                    "email": item["email"].lower(),
                    "primary": bool(item.get("primary")),
                    "verified": bool(item.get("verified")),
                }
            )
    return emails


def _pick_verified_email(emails: list[dict]) -> str | None:
    for item in emails:
        if item["primary"] and item["verified"]:
            return item["email"]
    for item in emails:
        if item["verified"]:
            return item["email"]
    return None


def _success_login(db: Session, user: User) -> RedirectResponse:
    response = _frontend_redirect("/")
    _clear_state_cookie(response)
    issue_session(db, response, user)
    db.commit()
    return response


def _linked_account(db: Session, subject: str) -> OAuthAccount | None:
    return db.scalar(
        select(OAuthAccount).where(
            OAuthAccount.provider == PROVIDER,
            OAuthAccount.provider_subject == subject,
        )
    )


def _unique_github_username(db: Session, login_name: str, subject: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_]", "_", login_name).lower().strip("_") or "user"
    if len(cleaned) < 3:
        cleaned = f"{cleaned}_{subject}"
    candidates = [cleaned[:50], f"{cleaned[:40]}_{subject}"[:50]]
    for _ in range(3):
        suffix = re.sub(r"[^a-z0-9]", "", token_urlsafe(3).lower()) or "x"
        candidates.append(f"{cleaned[:40]}_{suffix}"[:50])
    for candidate in candidates:
        taken = db.scalar(select(User.id).where(User.username == candidate))
        if taken is None:
            return candidate
    return candidates[-1]


@router.get("/{provider}/callback")
def callback(
    provider: str,
    db: DbSession,
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
    token: str | None = Cookie(default=None, alias=COOKIE_NAME),
    state_cookie: str | None = Cookie(default=None, alias=STATE_COOKIE_NAME),
):
    if provider != PROVIDER:
        raise HTTPException(404, "Not found.")

    state_row = _lookup_state(db, state)
    # The DB row alone would let any browser that learns a state+code pair
    # complete the flow (login CSRF / linking under the wrong session).
    # Require the cookie planted by /start in this same browser. A mismatch
    # does not burn the state, so the initiating browser can still finish.
    browser_ok = (
        state_row is not None
        and bool(state_cookie)
        and bool(state)
        and compare_digest(state_cookie.encode(), state.encode())
    )

    if error:
        if not browser_ok:
            return _frontend_redirect("/login", oauth_error="invalid_state")
        assert state_row is not None
        _burn_state(db, state_row)
        db.commit()
        code_name = "cancelled" if error == "access_denied" else "provider_error"
        dest = "/settings" if _is_linking_user(db, token, state_row) else "/login"
        return _frontend_redirect(dest, clear_state_cookie=True, oauth_error=code_name)

    if not _configured():
        return _frontend_redirect("/login", oauth_error="not_configured")

    if not browser_ok:
        return _frontend_redirect("/login", oauth_error="invalid_state")
    assert state_row is not None
    _burn_state(db, state_row)
    db.commit()  # burn before any network call: one attempt, any outcome

    # A link binds the GitHub subject to whoever holds the session *now*,
    # not just to whoever clicked Link earlier: reject after logout, and
    # reject when the browser has since signed in as a different account.
    failure_path = "/login"
    if state_row.mode == "link":
        if state_row.user_id is None:
            return _frontend_redirect(
                "/login", clear_state_cookie=True, oauth_error="invalid_state"
            )
        try:
            current = get_current_user(db, token)
        except HTTPException:
            return _frontend_redirect(
                "/login", clear_state_cookie=True, oauth_error="invalid_state"
            )
        if current.id != state_row.user_id:
            return _frontend_redirect(
                "/settings", clear_state_cookie=True, oauth_error="invalid_state"
            )
        failure_path = "/settings"

    if not code:
        return _frontend_redirect(
            failure_path, clear_state_cookie=True, oauth_error="provider_error"
        )
    try:
        access_token = _exchange_code(code)
        github_user = _fetch_github_user(access_token)
        emails = _fetch_github_emails(access_token)
    except ProviderError:
        return _frontend_redirect(
            failure_path, clear_state_cookie=True, oauth_error="provider_error"
        )

    subject = github_user["id"]
    login_name = github_user["login"]
    linked = _linked_account(db, subject)

    if state_row.mode == "link":
        assert state_row.user_id is not None  # checked against the session above
        if linked is not None and linked.user_id != state_row.user_id:
            return _frontend_redirect(
                "/settings", clear_state_cookie=True, oauth_error="already_linked"
            )
        if linked is None:
            db.add(
                OAuthAccount(
                    user_id=state_row.user_id,
                    provider=PROVIDER,
                    provider_subject=subject,
                    provider_login=login_name,
                )
            )
            try:
                db.commit()
            except IntegrityError:
                db.rollback()
                return _frontend_redirect(
                    "/settings", clear_state_cookie=True, oauth_error="already_linked"
                )
        return _frontend_redirect("/settings", clear_state_cookie=True, oauth="linked")

    if linked is not None:
        user = db.get(User, linked.user_id)
        if user is None:
            return _frontend_redirect(
                "/login", clear_state_cookie=True, oauth_error="provider_error"
            )
        if not user.is_active:
            return _frontend_redirect(
                "/login", clear_state_cookie=True, oauth_error="account_inactive"
            )
        return _success_login(db, user)

    email = _pick_verified_email(emails)
    if email is None:
        return _frontend_redirect(
            "/login", clear_state_cookie=True, oauth_error="no_verified_email"
        )
    # D09: a matching email alone never merges into an existing password account.
    if db.scalar(select(User.id).where(User.email == email)) is not None:
        return _frontend_redirect(
            "/login", clear_state_cookie=True, oauth_error="email_taken_link_required"
        )

    for _attempt in range(3):
        username = _unique_github_username(db, login_name, subject)
        user = User(
            email=email,
            username=username,
            password_hash=hash_password(token_urlsafe(32)),
            email_verified=True,
            password_login_enabled=False,
        )
        db.add(user)
        try:
            db.flush()
            db.add(
                OAuthAccount(
                    user_id=user.id,
                    provider=PROVIDER,
                    provider_subject=subject,
                    provider_login=login_name,
                )
            )
            response = _frontend_redirect("/", clear_state_cookie=True)
            issue_session(db, response, user)
            db.commit()
            return response
        except IntegrityError:
            db.rollback()
            linked = _linked_account(db, subject)
            if linked is not None:
                existing = db.get(User, linked.user_id)
                if existing is not None and existing.is_active:
                    return _success_login(db, existing)
                return _frontend_redirect(
                    "/login", clear_state_cookie=True, oauth_error="account_inactive"
                )
            if db.scalar(select(User.id).where(User.email == email)) is not None:
                return _frontend_redirect(
                    "/login",
                    clear_state_cookie=True,
                    oauth_error="email_taken_link_required",
                )
    return _frontend_redirect(
        "/login", clear_state_cookie=True, oauth_error="provider_error"
    )


@router.get("/{provider}/status")
def status(
    provider: str,
    response: Response,
    db: DbSession,
    token: str | None = Cookie(default=None, alias=COOKIE_NAME),
):
    if provider != PROVIDER:
        raise HTTPException(404, "Not found.")
    user = get_current_user(db, token)
    linked = db.scalar(
        select(OAuthAccount).where(
            OAuthAccount.provider == PROVIDER,
            OAuthAccount.user_id == user.id,
        )
    )
    response.headers["Cache-Control"] = "no-store"
    return {
        "provider": PROVIDER,
        "linked": linked is not None,
        "login": linked.provider_login if linked is not None else None,
    }


@router.delete(
    "/{provider}",
    status_code=204,
    dependencies=[Depends(require_trusted_origin)],
)
def unlink(
    provider: str,
    db: DbSession,
    token: str | None = Cookie(default=None, alias=COOKIE_NAME),
):
    if provider != PROVIDER:
        raise HTTPException(404, "Not found.")
    user = get_current_user(db, token)
    linked = db.scalar(
        select(OAuthAccount).where(
            OAuthAccount.provider == PROVIDER,
            OAuthAccount.user_id == user.id,
        )
    )
    if linked is None:
        return Response(status_code=204)
    others = db.scalar(
        select(OAuthAccount).where(
            OAuthAccount.user_id == user.id,
            OAuthAccount.provider != PROVIDER,
        )
    )
    if not user.password_login_enabled and others is None:
        raise HTTPException(409, "Cannot unlink your only sign-in method.")
    db.delete(linked)
    db.commit()
    return Response(status_code=204)
