from tests.test_auth import account, auth, credentials  # noqa: F401  (reuse fixtures)
from tests.test_comments import make_post, other_client  # noqa: F401  (reuse helpers)
from tests.test_comments import sign_in
from tests.test_friends import befriend


def test_like_requires_session(auth):
    client, _ = auth
    assert client.put("/api/posts/1/like").status_code == 401


def test_like_unknown_post_is_404(auth, account):
    client, _ = auth
    sign_in(client, account)

    assert client.put("/api/posts/999999/like").status_code == 404
    assert client.delete("/api/posts/999999/like").status_code == 404


def test_like_increments_count_and_sets_liked_by_me(auth, account):
    client, _ = auth
    sign_in(client, account)
    post = make_post(client)

    response = client.put(f"/api/posts/{post['id']}/like")

    assert response.status_code == 200
    assert response.json()["like_count"] == 1
    assert response.json()["liked_by_me"] is True


def test_liking_twice_counts_once(auth, account):
    client, _ = auth
    sign_in(client, account)
    post = make_post(client)

    client.put(f"/api/posts/{post['id']}/like")
    response = client.put(f"/api/posts/{post['id']}/like")

    assert response.status_code == 200
    assert response.json()["like_count"] == 1


def test_unlike_removes_the_like_and_is_repeatable(auth, account):
    client, _ = auth
    sign_in(client, account)
    post = make_post(client)
    client.put(f"/api/posts/{post['id']}/like")

    first = client.delete(f"/api/posts/{post['id']}/like")
    second = client.delete(f"/api/posts/{post['id']}/like")

    assert first.json()["like_count"] == 0
    assert first.json()["liked_by_me"] is False
    assert second.status_code == 200
    assert second.json()["like_count"] == 0


def test_list_shows_count_for_everyone_but_liked_by_me_per_viewer(auth, account):
    client, _ = auth
    sign_in(client, account)
    post = make_post(client)
    client.put(f"/api/posts/{post['id']}/like")

    stranger = other_client("liker_viewer")
    try:
        befriend(client, stranger, stranger.get('/api/auth/me').json()['id'])
        listed = stranger.get("/api/posts").json()
    finally:
        stranger.__exit__(None, None, None)

    match = next(item for item in listed if item["id"] == post["id"])
    assert match["like_count"] == 1
    assert match["liked_by_me"] is False


def test_list_marks_posts_liked_by_the_viewer(auth, account):
    client, _ = auth
    sign_in(client, account)
    post = make_post(client)
    client.put(f"/api/posts/{post['id']}/like")

    listed = client.get("/api/posts").json()

    match = next(item for item in listed if item["id"] == post["id"])
    assert match["liked_by_me"] is True
    assert match["like_count"] == 1
