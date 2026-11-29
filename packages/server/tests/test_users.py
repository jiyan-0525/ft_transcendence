from fastapi.testclient import TestClient

from app.main import app
from tests.test_auth import account, auth, credentials  # noqa: F401  (reuse fixtures)


def sign_in(client, acc):
    assert client.post("/api/auth/register", json=acc).status_code == 201
    assert client.post("/api/auth/login", json=credentials(acc)).status_code == 200
    return client.get("/api/auth/me").json()


def test_profile_requires_session(auth, account):
    client, _ = auth
    assert client.get(f"/api/users/{account['username']}").status_code == 401


def test_unknown_user_returns_404(auth, account):
    client, _ = auth
    sign_in(client, account)
    assert client.get("/api/users/nobody_here_123").status_code == 404


def test_own_profile_is_marked_as_me(auth, account):
    client, _ = auth
    me = sign_in(client, account)

    response = client.get(f"/api/users/{me['username']}")

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == me["id"]
    assert body["username"] == me["username"]
    assert body["is_me"] is True


def test_other_profile_is_not_me(auth, account):
    client, _ = auth
    sign_in(client, account)

    with TestClient(app, base_url="https://testserver") as other:
        other_account = {
            "email": "other.profile@example.com",
            "username": "other_profile_user",
            "password": "Aa1!aaaa",
        }
        other_me = sign_in(other, other_account)

    response = client.get(f"/api/users/{other_me['username']}")

    assert response.status_code == 200
    assert response.json()["is_me"] is False


def test_public_profile_hides_private_fields(auth, account):
    client, _ = auth
    me = sign_in(client, account)

    body = client.get(f"/api/users/{me['username']}").json()

    assert set(body) == {"id", "username", "bio", "avatar_url", "created_at", "is_me"}
    assert "email" not in body
    assert "role" not in body
    assert "password_hash" not in body


def test_new_profile_has_empty_bio_and_default_avatar(auth, account):
    client, _ = auth
    me = sign_in(client, account)

    body = client.get(f"/api/users/{me['username']}").json()

    assert body["bio"] is None
    assert body["avatar_url"] is None
