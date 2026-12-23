from fastapi.testclient import TestClient

from app.main import app
from tests.test_auth import account, auth  # noqa: F401
from tests.test_friends import login, new_account


def test_search_requires_auth():
    with TestClient(app, base_url="https://testserver") as client:
        assert client.get("/api/search").status_code == 401


def test_search_respects_post_visibility(auth, account):
    a, _ = auth
    login(a, account)
    apost = a.post("/api/posts", json={"body": "Secret alpha note"}).json()

    with (
        TestClient(app, base_url="https://testserver") as b,
        TestClient(app, base_url="https://testserver") as c,
    ):
        bid = login(b, new_account())
        login(c, new_account())
        bpost = b.post("/api/posts", json={"body": "Secret beta note"}).json()
        cpost = c.post("/api/posts", json={"body": "Secret gamma note"}).json()

        def post_ids(client, q="Secret"):
            res = client.get(f"/api/search?type=posts&q={q}")
            assert res.status_code == 200
            return {item["id"] for item in res.json()["items"]}

        # Before friendship: users only see their own posts
        assert post_ids(a) == {apost["id"]}
        assert post_ids(b) == {bpost["id"]}
        assert post_ids(c) == {cpost["id"]}

        # Become friends: a and b see each other's posts, not c's
        req = a.post("/api/friends/requests", json={"user_id": bid}).json()
        assert b.post(f"/api/friends/requests/{req['id']}/accept").status_code == 200
        assert post_ids(a) == {apost["id"], bpost["id"]}
        assert post_ids(b) == {apost["id"], bpost["id"]}
        assert post_ids(c) == {cpost["id"]}


def test_search_pagination_sort_and_like_escape(auth, account):
    a, _ = auth
    login(a, account)
    p1 = a.post("/api/posts", json={"body": "alpha_1 special 100%"}).json()
    p2 = a.post("/api/posts", json={"body": "alphaX1 plain"}).json()
    p3 = a.post("/api/posts", json={"body": "alpha note three"}).json()

    # LIKE wildcards are escaped so '_' only matches literal underscore
    escaped = a.get("/api/search?type=posts&q=alpha_1").json()
    assert {item["id"] for item in escaped["items"]} == {p1["id"]}

    # Sort recent vs oldest
    recent = a.get("/api/search?type=posts&q=alpha&sort=recent").json()
    assert [item["id"] for item in recent["items"]] == [p3["id"], p2["id"], p1["id"]]

    oldest = a.get("/api/search?type=posts&q=alpha&sort=oldest").json()
    assert [item["id"] for item in oldest["items"]] == [p1["id"], p2["id"], p3["id"]]

    # Pagination
    page1 = a.get("/api/search?type=posts&q=alpha&sort=recent&limit=2&offset=0").json()
    assert page1["total"] == 3
    assert page1["has_more"] is True
    assert [item["id"] for item in page1["items"]] == [p3["id"], p2["id"]]

    page2 = a.get("/api/search?type=posts&q=alpha&sort=recent&limit=2&offset=2").json()
    assert page2["total"] == 3
    assert page2["has_more"] is False
    assert [item["id"] for item in page2["items"]] == [p1["id"]]
