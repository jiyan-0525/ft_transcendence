from app.media import PHOTO_MAX_BYTES
from tests.test_auth import account, auth, credentials  # noqa: F401  (reuse fixtures)
from tests.test_users import JPEG, PNG, sign_in, upload_dir  # noqa: F401  (reuse fixtures)


def post_photo(client, data, body=None, filename="photo.jpg", content_type="image/jpeg"):
    fields = {"body": body} if body is not None else {}
    return client.post(
        "/api/posts/photo",
        data=fields,
        files={"file": (filename, data, content_type)},
    )


def test_photo_post_requires_session(auth, upload_dir):
    client, _ = auth
    assert post_photo(client, JPEG).status_code == 401


def test_photo_post_with_caption_is_listed_with_image_url(auth, account, upload_dir):
    client, _ = auth
    sign_in(client, account)

    created = post_photo(client, JPEG, body="  Sunset  ")

    assert created.status_code == 201
    post = created.json()
    assert post["body"] == "Sunset"
    assert post["image_url"] == f"/api/posts/{post['id']}/image"
    listed = client.get("/api/posts").json()
    assert listed[0]["id"] == post["id"]
    assert listed[0]["image_url"] == post["image_url"]


def test_photo_post_without_caption_has_empty_body(auth, account, upload_dir):
    client, _ = auth
    sign_in(client, account)

    response = post_photo(client, JPEG)

    assert response.status_code == 201
    assert response.json()["body"] == ""


def test_post_image_is_served_with_its_content_type(auth, account, upload_dir):
    client, _ = auth
    sign_in(client, account)
    post = post_photo(client, PNG, filename="a.png", content_type="image/png").json()

    response = client.get(post["image_url"])

    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.content == PNG


def test_text_post_has_no_image(auth, account, upload_dir):
    client, _ = auth
    sign_in(client, account)

    response = client.post("/api/posts", json={"body": "Hello"})

    assert response.status_code == 201
    assert response.json()["image_url"] is None
    assert client.get(f"/api/posts/{response.json()['id']}/image").status_code == 404


def test_photo_post_rejects_wrong_bytes(auth, account, upload_dir):
    client, _ = auth
    sign_in(client, account)

    response = post_photo(client, b"not an image")

    assert response.status_code == 415
    assert response.json()["error"]["code"] == "UNSUPPORTED_MEDIA_TYPE"


def test_photo_post_rejects_oversize_image(auth, account, upload_dir):
    client, _ = auth
    sign_in(client, account)

    response = post_photo(client, JPEG + b"0" * PHOTO_MAX_BYTES)

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "FILE_TOO_LARGE"


def test_deleting_photo_post_removes_its_file(auth, account, upload_dir):
    client, _ = auth
    sign_in(client, account)
    post = post_photo(client, JPEG).json()
    assert [p for p in upload_dir.rglob("*") if p.is_file()]

    response = client.delete(f"/api/posts/{post['id']}")

    assert response.status_code == 204
    assert [p for p in upload_dir.rglob("*") if p.is_file()] == []
