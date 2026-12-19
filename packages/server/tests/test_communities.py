import re
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.main import app
from app.models import Community, CommunityMember
from tests.mailbox import verify_account
from tests.test_auth import auth, account, credentials  # noqa: F401


def sign_in(client, account):
    response = client.post("/api/auth/register", json=account)
    assert response.status_code == 201, response.text
    verify_account(client, account["email"])
    response = client.post("/api/auth/login", json=credentials(account))
    assert response.status_code == 200, response.text
    return response.json()


def other_account(account):
    suffix = uuid4().hex
    return {**account, "email": f"{suffix}@example.com", "username": f"user_{suffix}"}


def community_count(db):
    return db.scalar(select(func.count()).select_from(Community))


def create_community(client, **changes):
    response = client.post("/api/communities", json={"name": "Board Games", **changes})
    assert response.status_code == 201, response.text
    return response.json()


def test_create_community_makes_the_creator_owner(auth, account):
    client, db = auth
    me = sign_in(client, account)
    before = community_count(db)

    body = create_community(client, description="  Weekly games.  ")

    assert body["owner_id"] == me["id"]
    assert body["owner_username"] == me["username"]
    assert body["name"] == "Board Games"
    assert body["slug"].startswith("board-games")
    assert body["description"] == "Weekly games."
    assert body["visibility"] == "PUBLIC"
    assert body["member_count"] == 1
    assert body["viewer_role"] == "OWNER"

    # Check the database, not just the HTTP response.
    assert community_count(db) == before + 1
    members = db.scalars(
        select(CommunityMember).where(CommunityMember.community_id == body["id"])
    ).all()
    assert [(m.user_id, m.role, m.status) for m in members] == [(me["id"], "OWNER", "ACTIVE")]

    # Explicit PUBLIC is accepted; one user can create several communities.
    response = client.post("/api/communities", json={"name": "Chess", "visibility": "PUBLIC"})
    assert response.status_code == 201, response.text


def test_create_requires_login_and_trusted_origin(auth, account):
    client, db = auth
    before = community_count(db)

    assert client.post("/api/communities", json={"name": "Chess club"}).status_code == 401

    sign_in(client, account)
    response = client.post(
        "/api/communities",
        json={"name": "Chess club"},
        headers={"Origin": "https://untrusted.example"},
    )
    assert response.status_code == 403
    assert community_count(db) == before


@pytest.mark.parametrize(
    "payload",
    [
        {"name": "ab"},
        {"name": "   "},
        {"name": "x" * 81},
        {"name": "Chess", "description": "x" * 2001},
        {"name": "Chess", "visibility": "PRIVATE"},
        {"name": "Chess", "owner_id": 123},
        {"name": "Chess", "member_count": 50},
        {"name": "Chess", "role": "OWNER"},
        {"name": None},
        {},
    ],
)
def test_create_rejects_invalid_input(auth, account, payload):
    client, db = auth
    sign_in(client, account)
    before = community_count(db)

    response = client.post("/api/communities", json=payload)

    assert response.status_code == 422, response.text
    assert community_count(db) == before


@pytest.mark.parametrize("name", ["Café Ünïcode!!", "日本語クラブ", "---", "A" * 80])
def test_slug_is_clean_ascii_and_unique(auth, account, name):
    client, _ = auth
    sign_in(client, account)

    first = create_community(client, name=name)
    second = create_community(client, name=name)

    for slug in (first["slug"], second["slug"]):
        assert re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", slug)
        assert 3 <= len(slug) <= 80
    assert first["slug"] != second["slug"]


def test_detail_is_readable_by_non_members(auth, account):
    owner, db = auth
    me = sign_in(owner, account)
    community = create_community(owner)
    path = f"/api/communities/{community['slug']}"

    assert owner.get(path).json()["viewer_role"] == "OWNER"

    with TestClient(app, base_url="https://testserver") as other:
        assert other.get(path).status_code == 401  # not logged in

        sign_in(other, other_account(account))
        response = other.get(path)
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["id"] == community["id"]
        assert body["owner_id"] == me["id"]
        assert body["viewer_role"] is None
        assert body["member_count"] == 1
        assert "email" not in body

        assert other.get("/api/communities/no-such-community").status_code == 404

    # An archived community looks like it does not exist.
    row = db.get(Community, community["id"])
    row.archived_at = datetime.now(UTC)
    db.commit()
    assert owner.get(path).status_code == 404
    
    
def ids(response):
    assert response.status_code == 200, response.text
    return {item["id"] for item in response.json()["items"]}


def test_list_search_by_name_and_numeric_id(auth, account):
    client, _ = auth
    sign_in(client, account)
    tag = uuid4().hex[:8]
    chess = create_community(client, name=f"Chess {tag}")
    go = create_community(client, name=f"Go {tag}")

    body = client.get(f"/api/communities?q={tag.upper()}").json()
    assert body["total"] == 2
    assert {item["id"] for item in body["items"]} == {chess["id"], go["id"]}

    # An exact numeric ID matches too.
    assert go["id"] in ids(client.get(f"/api/communities?q={go['id']}"))

    # SQL wildcards are plain text; huge or zero numbers do not crash.
    assert client.get("/api/communities?q=%25").json()["total"] == 0
    assert client.get("/api/communities?q=_").json()["total"] == 0
    assert client.get("/api/communities?q=" + "9" * 100).json()["total"] == 0
    assert client.get("/api/communities?q=0").status_code == 200


def test_list_scopes_and_archived_communities(auth, account):
    owner, db = auth
    sign_in(owner, account)
    tag = uuid4().hex[:8]
    mine = create_community(owner, name=f"Mine {tag}")
    hidden = create_community(owner, name=f"Hidden {tag}")
    db.get(Community, hidden["id"]).archived_at = datetime.now(UTC)
    db.commit()

    assert ids(owner.get(f"/api/communities?q={tag}")) == {mine["id"]}
    assert ids(owner.get(f"/api/communities?q={tag}&scope=owned")) == {mine["id"]}
    assert ids(owner.get(f"/api/communities?q={tag}&scope=joined")) == {mine["id"]}
    assert owner.get(f"/api/communities?q={tag}").json()["items"][0]["viewer_role"] == "OWNER"

    with TestClient(app, base_url="https://testserver") as other:
        sign_in(other, other_account(account))
        assert ids(other.get(f"/api/communities?q={tag}")) == {mine["id"]}
        assert ids(other.get(f"/api/communities?q={tag}&scope=owned")) == set()
        assert ids(other.get(f"/api/communities?q={tag}&scope=joined")) == set()
        assert other.get(f"/api/communities?q={tag}").json()["items"][0]["viewer_role"] is None


def test_list_pagination_and_sorting(auth, account):
    client, _ = auth
    sign_in(client, account)
    tag = uuid4().hex[:8]
    made = [create_community(client, name=f"{name} {tag}") for name in ("Charlie", "alpha", "Bravo")]

    newest = client.get(f"/api/communities?q={tag}&sort=newest").json()
    assert [item["id"] for item in newest["items"]] == [m["id"] for m in reversed(made)]

    by_name = client.get(f"/api/communities?q={tag}&sort=name").json()
    assert [item["name"].split()[0] for item in by_name["items"]] == ["alpha", "Bravo", "Charlie"]

    first = client.get(f"/api/communities?q={tag}&sort=name&page=1&limit=2").json()
    assert (first["total"], first["page"], first["limit"], first["has_more"]) == (3, 1, 2, True)
    assert len(first["items"]) == 2

    second = client.get(f"/api/communities?q={tag}&sort=name&page=2&limit=2").json()
    assert second["has_more"] is False
    assert len(second["items"]) == 1

    empty = client.get(f"/api/communities?q={tag}&sort=name&page=3&limit=2").json()
    assert empty["items"] == []
    assert empty["total"] == 3
    assert empty["has_more"] is False


@pytest.mark.parametrize(
    "query",
    ["page=0", "page=1000001", "limit=0", "limit=101", "scope=everything", "sort=oldest", "q=" + "x" * 121],
)
def test_list_rejects_invalid_parameters(auth, account, query):
    client, _ = auth
    sign_in(client, account)

    assert client.get(f"/api/communities?{query}").status_code == 422


def test_list_requires_login(auth):
    client, _ = auth

    assert client.get("/api/communities").status_code == 401