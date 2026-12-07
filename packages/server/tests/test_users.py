from fastapi.testclient import TestClient

from app.main import app
from app.models import User
from tests.mailbox import verify_account
from tests.test_auth import account, auth, credentials  # noqa: F401  (reuse fixtures)


def sign_in(client, acc):
    assert client.post("/api/auth/register", json=acc).status_code == 201
    verify_account(client, acc["email"])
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

    assert set(body) == {"id", "username", "bio", "avatar_url", "created_at", "is_me", "public_id"}
    assert "email" not in body
    assert "role" not in body
    assert "password_hash" not in body


def test_new_profile_has_empty_bio_and_default_avatar(auth, account):
    client, _ = auth
    me = sign_in(client, account)

    body = client.get(f"/api/users/{me['username']}").json()

    assert body["bio"] is None
    assert body["avatar_url"] is None


def test_profile_lookup_aliases_and_numeric_username(auth, account):
    client, _ = auth
    me = sign_in(client, account)
    expected = client.get(f"/api/users/{me['username']}").json()
    assert expected['public_id'] == me['public_id']
    for path in (str(me['id']), f"by-id/{me['id']}",
                 f"by-username/{me['username']}", f"by-public-id/{me['public_id']}"):
        response = client.get('/api/users/' + path)
        assert response.status_code == 200
        assert response.json() == expected

    with TestClient(app, base_url="https://testserver") as other:
        numeric = dict(account, email="numeric.profile@example.com", username=str(me['id']))
        numeric_me = sign_in(other, numeric)
    # The canonical username route must not select somebody else's numeric ID.
    response = client.get(f"/api/users/{me['id']}")
    assert response.status_code == 200
    assert response.json()['id'] == numeric_me['id']
    assert client.get(f"/api/users/by-id/{me['id']}").json() == expected
    assert client.get('/api/users/' + '9' * 100).status_code == 404


def test_inactive_profile_is_unavailable_through_every_alias(auth, account):
    client, db = auth
    sign_in(client, account)
    with TestClient(app, base_url="https://testserver") as other:
        other_me = sign_in(other, dict(account, email="inactive.profile@example.com",
                                      username="inactive_profile_user"))
    target = db.get(User, other_me['id'])
    target.is_active = False
    db.commit()
    for path in (other_me['username'], str(other_me['id']), f"by-id/{other_me['id']}",
                 f"by-username/{other_me['username']}", f"by-public-id/{other_me['public_id']}"):
        assert client.get('/api/users/' + path).status_code == 404
