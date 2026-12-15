from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import UTC, datetime, timedelta
import base64
import json
from threading import Event as ThreadEvent
from time import monotonic, sleep

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select

from app.database import SessionLocal
from app import feed as feed_module
from app.main import app
from app.models import Article, Event, Friendship, Post, Share, User
from tests.test_auth import auth, account  # noqa: F401
from tests.test_friends import login, new_account, befriend
from tests.test_media import image_bytes, image_storage  # noqa: F401


@pytest.fixture
def people(auth, account):
    owner, db = auth
    with ExitStack() as stack:
        clients = [owner] + [stack.enter_context(TestClient(app, base_url="https://testserver")) for _ in range(2)]
        ids = [login(client, account if i == 0 else new_account()) for i, client in enumerate(clients)]
        yield clients, ids, db


def article(client, **changes):
    body = {"title": "Published story", "summary": "Summary", "body_markdown": "# Text", "publish": True}
    body.update(changes)
    response = client.post("/api/articles", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def event(client):
    start = datetime.now(UTC) + timedelta(days=3)
    response = client.post("/api/events", json=dict(title="Meetup", description="Event details",
        location="Heilbronn", capacity=3, starts_at=start.isoformat(), ends_at=(start+timedelta(hours=1)).isoformat()))
    assert response.status_code == 201, response.text
    return response.json()


def share(client, target_type, target_id, **changes):
    response = client.post("/api/shares", json=dict(target_type=target_type, target_id=target_id, **changes))
    assert response.status_code in (200, 201), response.text
    return response.json()


def items(client, path="/api/feed"):
    response = client.get(path)
    assert response.status_code == 200, response.text
    return response.json()["items"]


def test_feed_combines_posts_and_explicit_shares_with_friends_only_access(people):
    clients, ids, _ = people
    a, b, stranger = clients
    post = a.post("/api/posts", json={"body": "Private update"}).json()
    story = article(stranger)
    meeting = event(stranger)
    s1 = share(a, "ARTICLE", story["id"], body="Read this")
    s2 = share(a, "EVENT", meeting["id"])
    assert {x["key"] for x in items(a)} == {f"post:{post['id']}", s1["key"], s2["key"]}
    assert items(b) == []
    assert items(stranger) == []  # Publishing a source does not auto-share to Feed.
    befriend(a, b, ids[1])
    visible = items(b)
    assert {x["kind"] for x in visible} == {"POST", "SHARE"}
    assert {x["target"]["type"] for x in visible if x["target"]} == {"ARTICLE", "EVENT"}
    assert len(items(b, "/api/feed?type=article")) == 1
    assert len(items(b, "/api/feed?type=event")) == 1
    assert len(items(b, "/api/feed?type=post")) == 1
    assert len(items(b, "/api/feed?type=share")) == 2
    assert items(b, "/api/feed?scope=friends") == visible
    assert a.delete(f"/api/friends/{ids[1]}").status_code == 204
    assert items(b) == []
    assert b.get(f"/api/posts/{post['id']}").status_code == 404


def test_share_idempotency_ownership_and_no_original_deletion(people):
    clients, ids, db = people
    a, b, _ = clients
    story = article(a)
    first = a.post("/api/shares", json={"target_type": "ARTICLE", "target_id": story["id"], "body": "Read"})
    assert first.status_code == 201
    second = a.post("/api/shares", json={"target_type": "ARTICLE", "target_id": story["id"], "body": "Read"})
    assert second.status_code == 200
    assert second.json() == first.json()
    assert a.post("/api/shares", json={"target_type": "ARTICLE", "target_id": story["id"], "body": "Different"}).status_code == 409
    share_id = first.json()["id"]
    assert db.scalar(select(func.count()).select_from(Share)) == 1
    assert b.delete(f"/api/shares/{share_id}").status_code == 403
    assert a.delete(f"/api/shares/{share_id}").status_code == 204
    assert a.delete(f"/api/shares/{share_id}").status_code == 204
    assert db.get(Article, story["id"]) is not None
    assert a.get(f"/api/articles/{story['slug']}").status_code == 200
    assert items(a) == []


@pytest.mark.parametrize("body", [
    {"target_type": "POST", "target_id": 1}, {"target_type": "ARTICLE", "target_id": 0},
    {"target_type": "ARTICLE", "target_id": True}, {"target_type": "EVENT", "target_id": 2**80},
    {"target_type": "ARTICLE", "target_id": 1, "author_id": 1},
    {"target_type": "ARTICLE", "target_id": 1, "visibility": "PUBLIC"},
    {"target_type": "ARTICLE", "target_id": 1, "body": "x"*2001},
])
def test_share_validation_rejects_forged_or_unbounded_input(people, body):
    clients, _, db = people
    assert clients[0].post("/api/shares", json=body).status_code == 422
    assert db.scalar(select(func.count()).select_from(Share)) == 0


def test_draft_missing_inactive_and_cancelled_targets(people):
    clients, ids, db = people
    a, b, _ = clients
    draft = article(a, publish=False)
    for client in (a, b):
        assert client.post("/api/shares", json={"target_type": "ARTICLE", "target_id": draft["id"]}).status_code == 404
    assert a.post("/api/shares", json={"target_type": "EVENT", "target_id": 2147483647}).status_code == 404
    meeting = event(a)
    assert a.post(f"/api/events/{meeting['id']}/cancel").status_code == 200
    assert b.post("/api/shares", json={"target_type": "EVENT", "target_id": meeting["id"]}).status_code == 409
    story = article(a)
    db.get(User, ids[0]).is_active = False
    db.commit()
    assert b.post("/api/shares", json={"target_type": "ARTICLE", "target_id": story["id"]}).status_code == 404


def test_shares_follow_live_edits_cancellation_and_deleted_sources(people):
    clients, ids, db = people
    a, b, c = clients
    befriend(a, b, ids[1])
    story = article(c)
    meeting = event(c)
    s1 = share(a, "ARTICLE", story["id"])
    s2 = share(a, "EVENT", meeting["id"])
    assert c.patch(f"/api/articles/{story['id']}", json={"title": "Edited title"}).status_code == 200
    current = {x["key"]: x for x in items(b)}
    assert current[s1["key"]]["target"]["title"] == "Edited title"
    assert c.post(f"/api/events/{meeting['id']}/cancel").status_code == 200
    current = {x["key"]: x for x in items(b)}
    assert current[s2["key"]]["target"]["status"] == "CANCELLED"
    # A share is not an immutable snapshot or a grant to a hidden source.
    db.get(Article, story["id"]).published_at = None
    db.commit()
    assert s1["key"] not in {x["key"] for x in items(b)}
    assert c.delete(f"/api/articles/{story['id']}").status_code == 204
    assert db.get(Share, s1["id"]) is None
    assert a.delete(f"/api/shares/{s2['id']}").status_code == 204
    assert db.get(Event, meeting["id"]) is not None


def test_profile_content_filters_private_posts_shares_and_drafts(people):
    clients, ids, _ = people
    a, b, c = clients
    post = a.post("/api/posts", json={"body": "Only friends"}).json()
    published = article(a)
    draft = article(a, publish=False)
    meeting = event(a)
    shared = share(a, "ARTICLE", published["id"])
    path = f"/api/users/{ids[0]}/content"
    assert {x["key"] for x in items(b, path)} == {f"article:{published['id']}", f"event:{meeting['id']}"}
    assert f"article:{draft['id']}" not in {x["key"] for x in items(a, path)}
    befriend(a, b, ids[1])
    assert {x["key"] for x in items(b, path)} == {
        f"post:{post['id']}", f"article:{published['id']}", f"event:{meeting['id']}", shared["key"]}
    assert {x["kind"] for x in items(b, path + "?type=article")} == {"ARTICLE", "SHARE"}
    assert {x["kind"] for x in items(b, path + "?type=share")} == {"SHARE"}
    assert a.get(f"/api/users/{ids[2]}/content").status_code == 200


def test_profile_friends_are_owner_and_friends_only_and_hide_private_fields(people):
    clients, ids, db = people
    a, b, c = clients
    befriend(a, b, ids[1])
    befriend(a, c, ids[2])
    path = f"/api/users/{ids[0]}/friends"
    page = a.get(path + "?limit=1").json()
    assert page["total"] == 2 and page["has_more"] is True
    assert set(page["items"][0]) == {"id", "public_id", "username", "avatar_url", "since"}
    assert b.get(path).status_code == 200
    assert a.delete(f"/api/friends/{ids[2]}").status_code == 204
    assert c.get(path).status_code == 403
    db.get(User, ids[1]).is_active = False
    db.commit()
    assert a.get(path).json()["items"] == []
    assert a.get(f"/api/users/{ids[1]}/friends").status_code == 404


def test_single_post_and_image_share_the_same_permissions(people):
    clients, ids, db = people
    a, b, _ = clients
    image = a.post("/api/media", files={"file": ("post.png", image_bytes())}).json()
    post = a.post("/api/posts", json={"body": "Image", "media_ids": [image["id"]]}).json()
    path = f"/api/posts/{post['id']}"
    assert b.get(path).status_code == 404
    assert b.get(image["url"]).status_code == 404
    befriend(a, b, ids[1])
    assert b.get(path).json()["media"][0]["url"] == image["url"]
    assert b.get(image["url"]).status_code == 200
    assert b.put(path + "/like").status_code == 200
    assert b.get(path).json()["liked_by_me"] is True
    assert items(b)[0]["post"]["like_count"] == 1
    db.get(User, ids[0]).is_active = False
    db.commit()
    assert b.get(path).status_code == 404
    assert b.get(image["url"]).status_code == 404
    assert b.get(path + "/comments").status_code == 404
    assert items(b) == []


def test_cursor_pagination_with_equal_times_and_inserts_is_stable(people):
    clients, ids, db = people
    a, b, c = clients
    befriend(a, b, ids[1])
    for i in range(4):
        assert a.post("/api/posts", json={"body": str(i)}).status_code == 201
    shared = share(a, "ARTICLE", article(c)["id"])
    timestamp = datetime.now(UTC) - timedelta(days=1)
    for post in db.scalars(select(Post)):
        post.created_at = timestamp
    db.get(Share, shared["id"]).created_at = timestamp
    db.commit()
    first = b.get("/api/feed?limit=2").json()
    assert first["has_more"] and first["next_cursor"]
    newer = a.post("/api/posts", json={"body": "New while browsing"}).json()
    seen = [x["key"] for x in first["items"]]
    cursor = first["next_cursor"]
    while cursor:
        response = b.get("/api/feed", params={"limit": 2, "before": cursor})
        assert response.status_code == 200, response.text
        page = response.json()
        seen += [x["key"] for x in page["items"]]
        cursor = page["next_cursor"]
    assert len(seen) == len(set(seen)) == 5
    assert f"post:{newer['id']}" not in seen
    assert b.get(f"/api/users/{ids[0]}/content", params={"before": first["next_cursor"]}).status_code == 422
    assert b.get("/api/feed", params={"type": "post", "before": first["next_cursor"]}).status_code == 422
    assert a.delete(f"/api/friends/{ids[1]}").status_code == 204
    assert items(b, "/api/feed?before=" + first["next_cursor"]) == []


@pytest.mark.parametrize("path", [
    "/api/feed?limit=0", "/api/feed?type=unknown", "/api/feed?scope=communities",
    "/api/feed?before=bad!", "/api/feed?before=", "/api/users/0/content",
    "/api/users/2147483648/friends", "/api/posts/2147483648",
])
def test_invalid_read_inputs(people, path):
    assert people[0][0].get(path).status_code == 422


def test_auth_origin_and_missing_profiles(people):
    clients, ids, _ = people
    for path in ("/api/feed", f"/api/users/{ids[0]}/content", f"/api/users/{ids[0]}/friends", "/api/posts/1"):
        with TestClient(app, base_url="https://testserver") as anonymous:
            assert anonymous.get(path).status_code == 401
    a = clients[0]
    story = article(a)
    body = dict(target_type="ARTICLE", target_id=story["id"])
    assert a.post("/api/shares", json=body, headers={"Origin": "https://evil.example"}).status_code == 403
    shared = share(a, "ARTICLE", story["id"])
    assert a.delete(f"/api/shares/{shared['id']}", headers={"Origin": "https://evil.example"}).status_code == 403
    assert a.get("/api/users/2147483647/content").status_code == 404
    assert a.get("/api/users/2147483647/friends").status_code == 404
    assert a.get("/api/posts/2147483647").status_code == 404
    with TestClient(app, base_url="https://testserver") as anonymous:
        assert anonymous.post("/api/shares", json=body).status_code == 401
        assert anonymous.delete(f"/api/shares/{shared['id']}").status_code == 401


def test_cursor_rejects_oversized_id_in_well_formed_payload(people):
    payload = {"v": 1, "t": datetime.now(UTC).isoformat(), "k": 1, "id": 2**80, "context": "bad"}
    cursor = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
    assert people[0][0].get("/api/feed", params={"before": cursor}).status_code == 422


def test_simultaneous_duplicate_shares_persist_one_reference(monkeypatch):
    accounts = [new_account() for _ in range(2)]
    ids = []
    with ExitStack() as stack:
        clients = [stack.enter_context(TestClient(app, base_url="https://testserver")) for _ in range(3)]
        try:
            ids = [login(clients[i], accounts[i]) for i in range(2)]
            clients[2].cookies.update(clients[1].cookies)
            story = article(clients[0])
            entered, release = ThreadEvent(), ThreadEvent()
            holder = {}
            original_hydrate = feed_module.hydrate
            def paused_hydrate(db, rows, viewer_id):
                from sqlalchemy import text
                if not entered.is_set():
                    holder["pid"] = db.scalar(text("SELECT pg_backend_pid()"))
                    entered.set()
                    if not release.wait(10):
                        raise RuntimeError("Timed out waiting for share commit")
                return original_hydrate(db, rows, viewer_id)
            monkeypatch.setattr(feed_module, "hydrate", paused_hydrate)
            def submit(client):
                return client.post("/api/shares", json={"target_type": "ARTICLE", "target_id": story["id"]})
            with ThreadPoolExecutor(max_workers=2) as pool:
                first = pool.submit(submit, clients[1])
                try:
                    assert entered.wait(5)
                    second = pool.submit(submit, clients[2])
                    deadline = monotonic() + 5
                    blocked = False
                    from sqlalchemy import text
                    while monotonic() < deadline:
                        with SessionLocal() as db:
                            blocked = db.scalar(text("SELECT EXISTS (SELECT 1 FROM pg_stat_activity WHERE :pid = ANY(pg_blocking_pids(pid)))"), {"pid": holder["pid"]})
                        if blocked:
                            break
                        sleep(0.01)
                    assert blocked, "Second share did not wait for the source lock"
                finally:
                    release.set()
                results = [first.result(10), second.result(10)]
            assert sorted(r.status_code for r in results) == [200, 201]
            assert results[0].json()["id"] == results[1].json()["id"]
            with SessionLocal() as db:
                assert db.scalar(select(func.count()).select_from(Share).where(Share.author_id == ids[1])) == 1
        finally:
            with SessionLocal() as db:
                db.execute(delete(Share).where(Share.author_id.in_(ids)))
                db.execute(delete(Article).where(Article.author_id.in_(ids)))
                db.execute(delete(User).where(User.id.in_(ids)))
                db.commit()


def test_shared_cover_is_not_released_when_share_is_removed(people):
    clients, _, db = people
    image = clients[0].post("/api/media", files={"file": ("cover.png", image_bytes())}).json()
    story = article(clients[0], cover_media_id=image["id"])
    shared = share(clients[1], "ARTICLE", story["id"])
    assert shared["target"]["cover_url"] == image["url"]
    assert clients[1].delete(f"/api/shares/{shared['id']}").status_code == 204
    from app.models import MediaFile
    assert db.get(MediaFile, image["id"]).unreferenced_since is None
    assert clients[2].get(image["url"]).status_code == 200


@pytest.mark.parametrize("disabled", ["sharer", "source_author"])
def test_disabled_accounts_remove_shared_content_from_all_reads(people, disabled):
    clients, ids, db = people
    befriend(clients[0], clients[1], ids[1])
    story = article(clients[2])
    shared = share(clients[0], "ARTICLE", story["id"])
    assert shared["key"] in {x["key"] for x in items(clients[1])}
    db.get(User, ids[0] if disabled == "sharer" else ids[2]).is_active = False
    db.commit()
    assert items(clients[1]) == []
    response = clients[1].get(f"/api/users/{ids[0]}/content")
    assert response.status_code == (404 if disabled == "sharer" else 200)
    if disabled == "source_author":
        assert response.json()["items"] == []


def test_schema_matches_migration():
    from pathlib import Path
    from alembic import command
    from alembic.config import Config
    # conftest has already created and migrated this run's disposable schema.
    command.check(Config(str(Path(__file__).resolve().parents[1] / "alembic.ini")))
