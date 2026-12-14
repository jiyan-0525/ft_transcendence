"""GitHub OAuth: start/callback linking rules, state handling, unlink."""

from datetime import UTC, datetime, timedelta
from hashlib import sha256
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session

import app.oauth as oauth
from app.database import engine, get_db
from app.main import app
from app.models import OAuthAccount, OAuthState, User
from app.security import hash_password
from tests.mailbox import token_for

REDIRECT_URI = "http://localhost:8000/api/auth/oauth/github/callback"
PW_PASSWORD = "Aa1!aaaa"


@pytest.fixture
def auth():
    # Route commits stay inside an outer transaction, even on the local dev DB.
    with engine.connect() as connection:
        connection.begin()
        with Session(
            bind=connection,
            join_transaction_mode="create_savepoint",
            expire_on_commit=False,
        ) as db:
            app.dependency_overrides[get_db] = lambda: db
            try:
                with TestClient(app, base_url="https://testserver") as client:
                    yield client, db
            finally:
                app.dependency_overrides.pop(get_db)


@pytest.fixture(autouse=True)
def oauth_config(monkeypatch):
    monkeypatch.setattr(oauth.settings, "github_client_id", "test-client-id")
    monkeypatch.setattr(oauth.settings, "github_client_secret", SecretStr("test-secret"))
    monkeypatch.setattr(oauth.settings, "github_redirect_uri", REDIRECT_URI)


@pytest.fixture
def github(monkeypatch):
    fake = {
        "user": {"id": "12345", "login": "octo-cat", "email": None},
        "emails": [{"email": "octo@example.com", "primary": True, "verified": True}],
    }
    monkeypatch.setattr(oauth, "_exchange_code", lambda code: "fake-token")
    monkeypatch.setattr(oauth, "_fetch_github_user", lambda token: fake["user"])
    monkeypatch.setattr(oauth, "_fetch_github_emails", lambda token: fake["emails"])
    return fake


def redirect_params(response):
    assert response.status_code == 302
    parsed = urlparse(response.headers["location"])
    return parsed, parse_qs(parsed.query)


def start_state(client, mode="login"):
    response = client.get(f"/api/auth/oauth/github/start?mode={mode}", follow_redirects=False)
    _, params = redirect_params(response)
    return params["state"][0]


def do_callback(client, state):
    return client.get(
        f"/api/auth/oauth/github/callback?code=fake-code&state={state}",
        follow_redirects=False,
    )


def make_password_user(db, email=None, username=None):
    suffix = uuid4().hex[:8]
    user = User(
        email=email or f"pw{suffix}@example.com",
        username=username or f"pw_{suffix}",
        password_hash=hash_password(PW_PASSWORD),
        email_verified=True,
    )
    db.add(user)
    db.flush()
    return user


def login_password(client, user):
    response = client.post(
        "/api/auth/login", json={"email": user.email, "password": PW_PASSWORD}
    )
    assert response.status_code == 200


def fresh_client():
    return TestClient(app, base_url="https://testserver")


# --- start ---------------------------------------------------------------


def test_start_redirects_to_github_with_state(auth):
    client, db = auth
    response = client.get("/api/auth/oauth/github/start", follow_redirects=False)
    parsed, params = redirect_params(response)
    assert parsed.scheme == "https"
    assert parsed.netloc == "github.com"
    assert parsed.path == "/login/oauth/authorize"
    assert params["client_id"] == ["test-client-id"]
    assert params["redirect_uri"] == [REDIRECT_URI]
    assert "user:email" in params["scope"][0]
    state = params["state"][0]

    row = db.scalar(
        select(OAuthState).where(OAuthState.state_hash == sha256(state.encode()).hexdigest())
    )
    assert row is not None
    assert row.mode == "login"
    assert row.user_id is None
    assert row.used_at is None
    # The browser-binding cookie mirrors the raw state for this flow.
    assert response.cookies.get("oauth_state") == state


def test_start_not_configured_redirects_with_error(auth, monkeypatch):
    client, _ = auth
    monkeypatch.setattr(oauth.settings, "github_client_id", None)
    response = client.get("/api/auth/oauth/github/start", follow_redirects=False)
    _, params = redirect_params(response)
    assert params["oauth_error"] == ["not_configured"]


def test_start_link_requires_login(auth):
    client, _ = auth
    response = client.get("/api/auth/oauth/github/start?mode=link", follow_redirects=False)
    parsed, _ = redirect_params(response)
    assert parsed.path == "/login"


# --- callback: login / create -------------------------------------------


def test_callback_creates_oauth_only_user_and_session(auth, github):
    client, db = auth
    response = do_callback(client, start_state(client))
    parsed, params = redirect_params(response)
    assert parsed.path == "/"
    assert "oauth_error" not in params

    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["username"] == "octo_cat"
    assert me.json()["email"] == "octo@example.com"

    user = db.scalar(select(User).where(User.email == "octo@example.com"))
    assert user.email_verified is True
    assert user.password_login_enabled is False
    link = db.scalar(select(OAuthAccount).where(OAuthAccount.provider_subject == "12345"))
    assert link.user_id == user.id
    assert link.provider_login == "octo-cat"

    other = fresh_client()
    assert other.post(
        "/api/auth/login", json={"email": "octo@example.com", "password": "AnyPass1!"}
    ).status_code == 401


def test_callback_returning_user_reuses_account(auth, github):
    client, db = auth
    do_callback(client, start_state(client))
    first_id = db.scalar(select(User.id).where(User.email == "octo@example.com"))

    other = fresh_client()
    do_callback(other, start_state(other))
    assert other.get("/api/auth/me").json()["id"] == first_id
    rows = db.scalars(select(User).where(User.email == "octo@example.com")).all()
    assert len(rows) == 1


def test_callback_no_verified_email_creates_nothing(auth, github):
    client, db = auth
    github["emails"] = [{"email": "nope@example.com", "primary": True, "verified": False}]
    github["user"] = {"id": "555", "login": "noemail", "email": None}
    _, params = redirect_params(do_callback(client, start_state(client)))
    assert params["oauth_error"] == ["no_verified_email"]
    assert db.scalar(select(User).where(User.email == "nope@example.com")) is None
    assert db.scalar(select(OAuthAccount).where(OAuthAccount.provider_subject == "555")) is None


# --- callback: linking rules (D09) ---------------------------------------


def test_callback_email_collision_does_not_merge(auth, github):
    client, db = auth
    existing = make_password_user(db, email="collide@example.com")
    github["user"] = {"id": "999", "login": "other", "email": None}
    github["emails"] = [{"email": "collide@example.com", "primary": True, "verified": True}]

    _, params = redirect_params(do_callback(client, start_state(client)))
    assert params["oauth_error"] == ["email_taken_link_required"]
    assert db.scalar(select(OAuthAccount).where(OAuthAccount.provider_subject == "999")) is None
    assert client.get("/api/auth/me").status_code == 401
    assert existing.password_login_enabled is True


def test_link_flow_then_github_login_lands_on_password_account(auth, github):
    client, db = auth
    user = make_password_user(db, email="linkme@example.com")
    login_password(client, user)
    github["user"] = {"id": "999", "login": "other", "email": None}
    github["emails"] = [{"email": "linkme@example.com", "primary": True, "verified": True}]

    parsed, params = redirect_params(do_callback(client, start_state(client, "link")))
    assert parsed.path == "/settings"
    assert params["oauth"] == ["linked"]
    link = db.scalar(select(OAuthAccount).where(OAuthAccount.provider_subject == "999"))
    assert link.user_id == user.id

    other = fresh_client()
    do_callback(other, start_state(other))
    assert other.get("/api/auth/me").json()["username"] == user.username


def test_link_conflict_already_linked_to_other(auth, github):
    client, db = auth
    first = make_password_user(db)
    second = make_password_user(db)
    db.add(OAuthAccount(user_id=first.id, provider="github", provider_subject="777", provider_login="taken"))
    db.flush()
    github["user"] = {"id": "777", "login": "taken", "email": None}

    login_password(client, second)
    parsed, params = redirect_params(do_callback(client, start_state(client, "link")))
    assert parsed.path == "/settings"
    assert params["oauth_error"] == ["already_linked"]
    link = db.scalar(select(OAuthAccount).where(OAuthAccount.provider_subject == "777"))
    assert link.user_id == first.id


# --- callback: browser binding and linking-session recheck --------------


def test_callback_from_a_different_browser_is_rejected(auth, github):
    client, db = auth
    state = start_state(client)

    other = fresh_client()  # no oauth_state cookie: a different browser
    parsed, params = redirect_params(do_callback(other, state))
    assert parsed.path == "/login"
    assert params["oauth_error"] == ["invalid_state"]
    assert other.get("/api/auth/me").status_code == 401
    assert db.scalar(select(User).where(User.email == "octo@example.com")) is None
    assert db.scalar(select(OAuthAccount).where(OAuthAccount.provider_subject == "12345")) is None

    # The rejected attempt must not burn the state: the initiating browser
    # (which holds the cookie) can still complete the same flow.
    parsed, params = redirect_params(do_callback(client, state))
    assert parsed.path == "/"
    assert "oauth_error" not in params


def test_link_callback_after_logout_is_rejected(auth, github):
    client, db = auth
    user = make_password_user(db, email="linklogout@example.com")
    login_password(client, user)
    github["user"] = {"id": "999", "login": "other", "email": None}
    state = start_state(client, "link")

    assert client.post("/api/auth/logout").status_code == 204
    parsed, params = redirect_params(do_callback(client, state))
    assert parsed.path == "/login"
    assert params["oauth_error"] == ["invalid_state"]
    assert db.scalar(select(OAuthAccount).where(OAuthAccount.provider_subject == "999")) is None
    assert client.get("/api/auth/me").status_code == 401


def test_link_callback_after_account_switch_is_rejected(auth, github):
    client, db = auth
    first = make_password_user(db, email="linkfirst@example.com")
    second = make_password_user(db, email="linksecond@example.com")
    github["user"] = {"id": "999", "login": "other", "email": None}

    login_password(client, first)
    state = start_state(client, "link")
    assert client.post("/api/auth/logout").status_code == 204
    login_password(client, second)

    parsed, params = redirect_params(do_callback(client, state))
    assert parsed.path == "/settings"
    assert params["oauth_error"] == ["invalid_state"]
    # Linked to nobody, and the callback did not replace the current session.
    assert db.scalar(select(OAuthAccount).where(OAuthAccount.provider_subject == "999")) is None
    assert client.get("/api/auth/me").json()["username"] == second.username


# --- callback: state handling --------------------------------------------


def test_state_replay_garbage_and_expired(auth, github):
    client, db = auth
    state = start_state(client)
    do_callback(client, state)
    _, params = redirect_params(do_callback(fresh_client(), state))
    assert params["oauth_error"] == ["invalid_state"]

    _, params = redirect_params(do_callback(fresh_client(), "garbage-state"))
    assert params["oauth_error"] == ["invalid_state"]

    expired_client = fresh_client()
    expired_state = start_state(expired_client)
    row = db.scalar(
        select(OAuthState).where(
            OAuthState.state_hash == sha256(expired_state.encode()).hexdigest()
        )
    )
    row.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    db.flush()
    _, params = redirect_params(do_callback(expired_client, expired_state))
    assert params["oauth_error"] == ["invalid_state"]


def test_callback_cancelled_burns_state(auth, github):
    client, _ = auth
    state = start_state(client)
    response = client.get(
        f"/api/auth/oauth/github/callback?error=access_denied&state={state}",
        follow_redirects=False,
    )
    _, params = redirect_params(response)
    assert params["oauth_error"] == ["cancelled"]

    _, params = redirect_params(do_callback(client, state))
    assert params["oauth_error"] == ["invalid_state"]


# --- username generation ---------------------------------------------------


def test_username_collision_gets_subject_suffix(auth, github):
    client, db = auth
    make_password_user(db, username="octo_cat")
    do_callback(client, start_state(client))
    user = db.scalar(select(User).where(User.email == "octo@example.com"))
    assert user.username == "octo_cat_12345"


def test_short_github_login_is_padded_to_valid_username(auth, github):
    client, db = auth
    github["user"] = {"id": "4242", "login": "ab", "email": None}
    github["emails"] = [{"email": "short@example.com", "primary": True, "verified": True}]
    do_callback(client, start_state(client))
    user = db.scalar(select(User).where(User.email == "short@example.com"))
    assert user.username == "ab_4242"


# --- status / unlink -------------------------------------------------------


def test_status_and_unlink_password_account(auth, github):
    client, db = auth
    user = make_password_user(db)
    db.add(OAuthAccount(user_id=user.id, provider="github", provider_subject="31337", provider_login="fake-gh"))
    db.flush()
    login_password(client, user)

    body = client.get("/api/auth/oauth/github/status").json()
    assert body == {"provider": "github", "linked": True, "login": "fake-gh"}

    assert client.delete("/api/auth/oauth/github").status_code == 204
    body = client.get("/api/auth/oauth/github/status").json()
    assert body == {"provider": "github", "linked": False, "login": None}
    # Idempotent: unlinking again is also 204.
    assert client.delete("/api/auth/oauth/github").status_code == 204


def test_unlink_only_oauth_method_rejected(auth, github):
    client, db = auth
    do_callback(client, start_state(client))  # creates the OAuth-only user + session
    response = client.delete("/api/auth/oauth/github")
    assert response.status_code == 409
    assert response.json()["error"]["message"] == "Cannot unlink your only sign-in method."
    assert client.get("/api/auth/oauth/github/status").json()["linked"] is True


def test_status_and_unlink_require_login(auth):
    client, _ = auth
    assert client.get("/api/auth/oauth/github/status").status_code == 401
    assert client.delete("/api/auth/oauth/github").status_code == 401


# --- password reset for OAuth-only accounts -------------------------------


def test_password_reset_enables_password_login_for_oauth_only_user(auth, github):
    client, db = auth
    do_callback(client, start_state(client))  # creates the OAuth-only user
    user = db.scalar(select(User).where(User.email == "octo@example.com"))
    assert user.password_login_enabled is False

    assert client.post(
        "/api/auth/forgot-password", json={"email": "octo@example.com"}
    ).status_code == 202
    token = token_for("octo@example.com", "reset-password")
    assert fresh_client().post(
        "/api/auth/reset-password",
        json={"token": token, "new_password": "Bb2!a-secure-new-password"},
    ).status_code == 204

    db.expire_all()
    user = db.scalar(select(User).where(User.email == "octo@example.com"))
    assert user.password_login_enabled is True

    login_client = fresh_client()
    assert login_client.post(
        "/api/auth/login",
        json={"email": "octo@example.com", "password": "Bb2!a-secure-new-password"},
    ).status_code == 200
    # With a usable password the GitHub link is no longer the only sign-in
    # method, so the sole-method unlink refusal (409) no longer applies.
    assert login_client.delete("/api/auth/oauth/github").status_code == 204
