from tests.mailbox import verify_account
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.main import app
from app.models import User
from tests.test_auth import account, auth, credentials  # noqa: F401  (reuse fixtures)
def sign_in(client, acc):
    assert client.post('/api/auth/register', json=acc).status_code == 201
    verify_account(client, acc["email"])
    assert client.post('/api/auth/login', json=credentials(acc)).status_code == 200
    return client.get('/api/auth/me').json()



def make_post(client, body="Hello"):
    response = client.post("/api/posts", json={"body": body})
    assert response.status_code == 201
    return response.json()


def other_client(account_name):
    client = TestClient(app, base_url="https://testserver")
    client.__enter__()
    other = {
        "email": f"{account_name}@example.com",
        "username": account_name,
        "password": "Aa1!aaaa",
    }
    sign_in(client, other)
    return client


def test_comments_require_session(auth):
    client, _ = auth
    assert client.get("/api/posts/1/comments").status_code == 401


def test_comment_on_unknown_post_is_404(auth, account):
    client, _ = auth
    sign_in(client, account)

    assert client.post("/api/posts/999999/comments", json={"body": "hi"}).status_code == 404
    assert client.get("/api/posts/999999/comments").status_code == 404


def test_comments_are_listed_oldest_first(auth, account):
    client, _ = auth
    sign_in(client, account)
    post = make_post(client)

    client.post(f"/api/posts/{post['id']}/comments", json={"body": "first"})
    client.post(f"/api/posts/{post['id']}/comments", json={"body": "  second  "})

    listed = client.get(f"/api/posts/{post['id']}/comments").json()
    assert [c["body"] for c in listed] == ["first", "second"]
    assert listed[0]["author_username"] == account["username"]
    assert listed[0]["post_id"] == post["id"]


def test_blank_comment_is_rejected(auth, account):
    client, _ = auth
    sign_in(client, account)
    post = make_post(client)

    response = client.post(f"/api/posts/{post['id']}/comments", json={"body": "   "})

    assert response.status_code == 422


def test_comment_over_500_characters_is_rejected(auth, account):
    client, _ = auth
    sign_in(client, account)
    post = make_post(client)

    response = client.post(f"/api/posts/{post['id']}/comments", json={"body": "x" * 501})

    assert response.status_code == 422


def test_author_can_delete_own_comment(auth, account):
    client, _ = auth
    sign_in(client, account)
    post = make_post(client)
    comment = client.post(f"/api/posts/{post['id']}/comments", json={"body": "bye"}).json()

    response = client.delete(f"/api/comments/{comment['id']}")

    assert response.status_code == 204
    assert client.get(f"/api/posts/{post['id']}/comments").json() == []


def test_other_user_cannot_delete_comment(auth, account):
    client, _ = auth
    sign_in(client, account)
    post = make_post(client)
    comment = client.post(f"/api/posts/{post['id']}/comments", json={"body": "mine"}).json()

    stranger = other_client("stranger_user")
    try:
        response = stranger.delete(f"/api/comments/{comment['id']}")
    finally:
        stranger.__exit__(None, None, None)

    assert response.status_code == 403


def test_admin_can_delete_any_comment(auth, account):
    client, db = auth
    sign_in(client, account)
    post = make_post(client)
    comment = client.post(f"/api/posts/{post['id']}/comments", json={"body": "spam"}).json()

    other = other_client("commenter_user")
    try:
        other.post(f"/api/posts/{post['id']}/comments", json={"body": "other"})
    finally:
        other.__exit__(None, None, None)

    admin = db.query(User).filter(User.username == account["username"]).one()
    admin.role = "ADMIN"
    db.commit()

    response = client.delete(f"/api/comments/{comment['id']}")

    assert response.status_code == 204


def test_deleting_post_deletes_its_comments(auth, account):
    client, db = auth
    sign_in(client, account)
    post = make_post(client)
    client.post(f"/api/posts/{post['id']}/comments", json={"body": "gone soon"})

    assert client.delete(f"/api/posts/{post['id']}").status_code == 204

    assert client.get(f"/api/posts/{post['id']}/comments").status_code == 404
    remaining = db.execute(
        text("SELECT count(*) FROM comments WHERE post_id = :p"),
        {"p": post["id"]},
    ).scalar()
    assert remaining == 0
