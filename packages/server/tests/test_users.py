import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from tests.test_auth import account, auth, credentials  # noqa: F401  (reuse fixtures)

JPEG = b"\xff\xd8\xff\xe0" + b"0" * 100
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 100
WEBP = b"RIFF\x00\x00\x00\x00WEBPVP8 " + b"0" * 100


@pytest.fixture
def upload_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "upload_dir", tmp_path)
    return tmp_path


def upload(client, data, filename="avatar.jpg", content_type="image/jpeg"):
    return client.put("/api/users/me/avatar", files={"file": (filename, data, content_type)})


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


def test_update_bio_requires_session(auth):
    client, _ = auth
    assert client.patch("/api/users/me", json={"bio": "hi"}).status_code == 401


def test_update_bio_is_visible_on_public_profile(auth, account):
    client, _ = auth
    me = sign_in(client, account)

    response = client.patch("/api/users/me", json={"bio": "Photographer, coffee lover."})

    assert response.status_code == 200
    assert response.json()["bio"] == "Photographer, coffee lover."
    assert response.json()["is_me"] is True
    body = client.get(f"/api/users/{me['username']}").json()
    assert body["bio"] == "Photographer, coffee lover."


def test_blank_bio_is_stored_as_null(auth, account):
    client, _ = auth
    sign_in(client, account)
    client.patch("/api/users/me", json={"bio": "something"})

    response = client.patch("/api/users/me", json={"bio": "   "})

    assert response.status_code == 200
    assert response.json()["bio"] is None


def test_bio_is_stripped(auth, account):
    client, _ = auth
    sign_in(client, account)

    response = client.patch("/api/users/me", json={"bio": "  hello  "})

    assert response.json()["bio"] == "hello"


def test_bio_over_500_characters_is_rejected(auth, account):
    client, _ = auth
    sign_in(client, account)

    response = client.patch("/api/users/me", json={"bio": "x" * 501})

    assert response.status_code == 422


def test_bio_at_500_characters_is_accepted(auth, account):
    client, _ = auth
    sign_in(client, account)

    response = client.patch("/api/users/me", json={"bio": "x" * 500})

    assert response.status_code == 200


def test_update_bio_rejects_unknown_fields(auth, account):
    client, _ = auth
    sign_in(client, account)

    response = client.patch("/api/users/me", json={"bio": "hi", "role": "ADMIN"})

    assert response.status_code == 422


def test_update_bio_rejects_untrusted_origin(auth, account):
    client, _ = auth
    sign_in(client, account)

    response = client.patch(
        "/api/users/me",
        json={"bio": "hi"},
        headers={"Origin": "https://untrusted.example"},
    )

    assert response.status_code == 403


def test_upload_avatar_requires_session(auth, upload_dir):
    client, _ = auth
    assert upload(client, JPEG).status_code == 401


def test_upload_avatar_sets_avatar_url(auth, account, upload_dir):
    client, _ = auth
    sign_in(client, account)

    response = upload(client, JPEG)

    assert response.status_code == 200
    body = response.json()
    assert body["avatar_url"].startswith(f"/api/users/{account['username']}/avatar?v=")


def test_avatar_is_served_with_its_content_type(auth, account, upload_dir):
    client, _ = auth
    me = sign_in(client, account)
    upload(client, PNG, filename="a.png", content_type="image/png")

    response = client.get(f"/api/users/{me['username']}/avatar")

    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.content == PNG


def test_webp_and_png_are_accepted(auth, account, upload_dir):
    client, _ = auth
    sign_in(client, account)

    assert upload(client, WEBP, filename="a.webp", content_type="image/webp").status_code == 200
    assert upload(client, PNG, filename="a.png", content_type="image/png").status_code == 200


def test_wrong_bytes_are_rejected_even_with_image_mime(auth, account, upload_dir):
    client, _ = auth
    sign_in(client, account)

    response = upload(client, b"<html>not an image</html>")

    assert response.status_code == 415
    assert response.json()["error"]["code"] == "UNSUPPORTED_MEDIA_TYPE"


def test_oversize_avatar_is_rejected(auth, account, upload_dir):
    client, _ = auth
    sign_in(client, account)

    response = upload(client, JPEG + b"0" * (2 * 1024 * 1024))

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "FILE_TOO_LARGE"


def test_replacing_avatar_deletes_the_old_file(auth, account, upload_dir):
    client, _ = auth
    sign_in(client, account)
    upload(client, JPEG)
    first_files = set(upload_dir.rglob("*.jpg"))

    upload(client, PNG, filename="b.png", content_type="image/png")

    second_files = set(upload_dir.rglob("*"))
    assert len(first_files) == 1
    assert first_files.isdisjoint(second_files)
    assert len([p for p in second_files if p.is_file()]) == 1


def test_delete_avatar_resets_to_default(auth, account, upload_dir):
    client, _ = auth
    me = sign_in(client, account)
    upload(client, JPEG)

    response = client.delete("/api/users/me/avatar")

    assert response.status_code == 200
    assert response.json()["avatar_url"] is None
    assert client.get(f"/api/users/{me['username']}/avatar").status_code == 404
    assert [p for p in upload_dir.rglob("*") if p.is_file()] == []


def test_avatar_of_unknown_user_is_404(auth, account, upload_dir):
    client, _ = auth
    sign_in(client, account)

    assert client.get("/api/users/nobody_here_123/avatar").status_code == 404
