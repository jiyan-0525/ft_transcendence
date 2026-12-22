import re
from datetime import UTC, datetime
from io import BytesIO
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import func, select

from app.main import app
from app.models import Community, CommunityMember, Friendship, Notification, Post, User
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
    
    
def notice_count(db, recipient_id, kind="community_joined"):
    return db.scalar(
        select(func.count()).select_from(Notification).where(
            Notification.recipient_id == recipient_id, Notification.kind == kind
        )
    )


def membership_row(db, community_id, user_id):
    db.expire_all()
    return db.scalar(
        select(CommunityMember).where(
            CommunityMember.community_id == community_id,
            CommunityMember.user_id == user_id,
        )
    )


def test_join_is_immediate_and_idempotent(auth, account):
    owner, db = auth
    me = sign_in(owner, account)
    community = create_community(owner)
    path = f"/api/communities/{community['slug']}/join"

    with TestClient(app, base_url="https://testserver") as other:
        joiner = sign_in(other, other_account(account))

        response = other.post(path)
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["id"] == community["id"]
        assert body["viewer_role"] == "MEMBER"
        assert body["member_count"] == 2

        # Joining again changes nothing and sends no second notice.
        again = other.post(path)
        assert again.status_code == 200
        assert again.json()["member_count"] == 2
        rows = db.scalars(
            select(CommunityMember).where(
                CommunityMember.community_id == community["id"],
                CommunityMember.user_id == joiner["id"],
            )
        ).all()
        assert [(r.role, r.status) for r in rows] == [("MEMBER", "ACTIVE")]

        assert notice_count(db, me["id"]) == 1
        notice = db.scalar(select(Notification).where(
            Notification.recipient_id == me["id"], Notification.kind == "community_joined"))
        assert (notice.actor_id, notice.resource_id) == (joiner["id"], community["id"])

    # The owner is already a member: nothing changes, no self-notice.
    response = owner.post(path)
    assert response.status_code == 200
    assert response.json()["viewer_role"] == "OWNER"
    assert notice_count(db, me["id"]) == 1


def test_join_rejects_bad_requests(auth, account):
    client, db = auth
    assert client.post("/api/communities/board-games/join").status_code == 401

    sign_in(client, account)
    community = create_community(client)
    path = f"/api/communities/{community['slug']}/join"

    response = client.post(path, headers={"Origin": "https://untrusted.example"})
    assert response.status_code == 403
    assert client.post("/api/communities/no-such-community/join").status_code == 404

    db.get(Community, community["id"]).archived_at = datetime.now(UTC)
    db.commit()
    assert client.post(path).status_code == 404


def test_leave_rejoin_and_owner_cannot_leave(auth, account):
    owner, db = auth
    me = sign_in(owner, account)
    community = create_community(owner)
    base = f"/api/communities/{community['slug']}"

    # The owner must transfer ownership first.
    assert owner.post(f"{base}/leave").status_code == 409
    assert membership_row(db, community["id"], me["id"]).role == "OWNER"

    with TestClient(app, base_url="https://testserver") as other:
        joiner = sign_in(other, other_account(account))

        # Leaving without being a member does nothing.
        assert other.post(f"{base}/leave").status_code == 204
        assert membership_row(db, community["id"], joiner["id"]) is None

        assert other.post(f"{base}/join").status_code == 200
        assert other.get(f"{base}/members").status_code == 200

        assert other.post(f"{base}/leave").status_code == 204
        assert other.post(f"{base}/leave").status_code == 204  # safe to repeat
        assert membership_row(db, community["id"], joiner["id"]).status == "LEFT"
        assert notice_count(db, me["id"]) == 1  # leaving sends no notice

        # Access ends at once.
        assert other.get(f"{base}/members").status_code == 403
        detail = other.get(base).json()
        assert detail["viewer_role"] is None
        assert detail["member_count"] == 1

        # A voluntary leaver can come back; the owner is told again.
        response = other.post(f"{base}/join")
        assert response.status_code == 200
        assert response.json()["viewer_role"] == "MEMBER"
        assert membership_row(db, community["id"], joiner["id"]).status == "ACTIVE"
        assert notice_count(db, me["id"]) == 2


def test_removed_member_cannot_rejoin(auth, account):
    owner, db = auth
    sign_in(owner, account)
    community = create_community(owner)
    base = f"/api/communities/{community['slug']}"

    with TestClient(app, base_url="https://testserver") as other:
        joiner = sign_in(other, other_account(account))
        assert other.post(f"{base}/join").status_code == 200

        # The remove endpoint comes later; mark the row directly.
        membership_row(db, community["id"], joiner["id"]).status = "REMOVED"
        db.commit()

        assert other.post(f"{base}/join").status_code == 403
        assert other.post(f"{base}/leave").status_code == 204
        assert membership_row(db, community["id"], joiner["id"]).status == "REMOVED"
        assert other.get(f"{base}/members").status_code == 403


def test_roster_is_members_only_and_paginated(auth, account):
    owner, db = auth
    me = sign_in(owner, account)
    community = create_community(owner)
    base = f"/api/communities/{community['slug']}"
    path = f"{base}/members"

    body = owner.get(path).json()
    assert body["total"] == 1
    item = body["items"][0]
    assert set(item) == {"user_id", "public_id", "username", "avatar_url", "role", "joined_at"}
    assert item["user_id"] == me["id"]
    assert item["username"] == me["username"]
    assert item["role"] == "OWNER"
    assert item["public_id"] == db.get(User, me["id"]).public_id
    assert item["avatar_url"] is None

    with TestClient(app, base_url="https://testserver") as other:
        assert other.get(path).status_code == 401
        sign_in(other, other_account(account))
        assert other.get(path).status_code == 403  # a known community, but not a member
        assert other.get("/api/communities/no-such-community/members").status_code == 404

        assert other.post(f"{base}/join").status_code == 200
        body = other.get(path).json()
        assert body["total"] == 2
        assert [i["role"] for i in body["items"]] == ["OWNER", "MEMBER"]

        first = other.get(f"{path}?page=1&limit=1").json()
        assert (first["total"], first["has_more"], len(first["items"])) == (2, True, 1)
        assert first["items"][0]["role"] == "OWNER"
        last = other.get(f"{path}?page=2&limit=1").json()
        assert last["has_more"] is False
        assert last["items"][0]["role"] == "MEMBER"

        for query in ("page=0", "limit=0", "limit=101"):
            assert other.get(f"{path}?{query}").status_code == 422

            
def test_patch_updates_only_the_fields_sent(auth, account):
    owner, db = auth
    sign_in(owner, account)
    community = create_community(owner, description="Old text.")
    path = f"/api/communities/{community['slug']}"

    response = owner.patch(path, json={"name": "  Table Top Games  "})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["name"] == "Table Top Games"
    assert body["description"] == "Old text."  # left out = unchanged
    assert body["slug"] == community["slug"]  # the address never changes

    response = owner.patch(path, json={"description": ""})
    assert response.status_code == 200
    assert response.json()["description"] == ""
    assert response.json()["name"] == "Table Top Games"

    db.expire_all()
    row = db.get(Community, community["id"])
    assert (row.name, row.description, row.slug) == ("Table Top Games", "", community["slug"])


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"name": None},
        {"description": None},
        {"name": "ab"},
        {"name": "x" * 81},
        {"description": "x" * 2001},
        {"slug": "new-address"},
        {"owner_id": 2},
        {"visibility": "PUBLIC"},
        {"member_count": 5},
    ],
)
def test_patch_rejects_invalid_input(auth, account, payload):
    owner, db = auth
    sign_in(owner, account)
    community = create_community(owner, description="Keep me.")

    response = owner.patch(f"/api/communities/{community['slug']}", json=payload)

    assert response.status_code == 422, response.text
    db.expire_all()
    row = db.get(Community, community["id"])
    assert (row.name, row.description, row.slug) == ("Board Games", "Keep me.", community["slug"])


def test_patch_and_archive_need_the_owner(auth, account):
    owner, db = auth
    sign_in(owner, account)
    community = create_community(owner)
    path = f"/api/communities/{community['slug']}"
    untrusted = {"Origin": "https://untrusted.example"}

    assert owner.patch(path, json={"name": "New name"}, headers=untrusted).status_code == 403
    assert owner.delete(path, headers=untrusted).status_code == 403

    with TestClient(app, base_url="https://testserver") as other:
        assert other.patch(path, json={"name": "Hijack"}).status_code == 401
        assert other.delete(path).status_code == 401

        sign_in(other, other_account(account))
        # A non-member and then a plain member: neither may manage it.
        for _ in range(2):
            assert other.patch(path, json={"name": "Hijack"}).status_code == 403
            assert other.delete(path).status_code == 403
            assert other.post(f"{path}/join").status_code == 200
        assert other.get(path).json()["name"] == "Board Games"

    assert owner.patch("/api/communities/no-such-community", json={"name": "Whatever"}).status_code == 404
    db.expire_all()
    assert db.get(Community, community["id"]).archived_at is None


def test_archive_hides_the_community_and_notifies_members(auth, account):
    owner, db = auth
    me = sign_in(owner, account)
    community = create_community(owner, name=f"Archive Me {uuid4().hex[:8]}")
    path = f"/api/communities/{community['slug']}"

    with TestClient(app, base_url="https://testserver") as member, \
            TestClient(app, base_url="https://testserver") as outsider:
        joiner = sign_in(member, other_account(account))
        stranger = sign_in(outsider, other_account(account))
        assert member.post(f"{path}/join").status_code == 200

        assert owner.delete(path).status_code == 204

        # Nothing is deleted; only access disappears.
        db.expire_all()
        assert db.get(Community, community["id"]).archived_at is not None
        assert membership_row(db, community["id"], joiner["id"]).status == "ACTIVE"

        for client in (owner, member, outsider):
            assert client.get(path).status_code == 404
            assert client.get(f"{path}/members").status_code == 404
            assert client.post(f"{path}/join").status_code == 404
        assert community["id"] not in ids(owner.get("/api/communities?scope=joined"))
        assert community["id"] not in ids(owner.get("/api/communities"))

        # Active members hear about it once; the owner and strangers do not.
        assert notice_count(db, joiner["id"], "community_archived") == 1
        assert notice_count(db, me["id"], "community_archived") == 0
        assert notice_count(db, stranger["id"], "community_archived") == 0

        # The owner repeating it is fine; anyone else sees a missing community.
        assert owner.delete(path).status_code == 204
        assert notice_count(db, joiner["id"], "community_archived") == 1
        assert member.delete(path).status_code == 404
        assert outsider.delete(path).status_code == 404

    # The old address stays reserved.
    again = create_community(owner, name=community["name"])
    assert again["slug"] != community["slug"]


def new_user(account):
    with TestClient(app, base_url="https://testserver") as client:
        return sign_in(client, other_account(account))


def add_member(slug, account):
    """Register a new user who joins the community, using a throwaway client."""
    with TestClient(app, base_url="https://testserver") as client:
        user = sign_in(client, other_account(account))
        assert client.post(f"/api/communities/{slug}/join").status_code == 200
    return user


def test_owner_removes_a_member(auth, account):
    owner, db = auth
    me = sign_in(owner, account)
    community = create_community(owner)
    base = f"/api/communities/{community['slug']}"

    with TestClient(app, base_url="https://testserver") as member:
        joiner = sign_in(member, other_account(account))
        assert member.post(f"{base}/join").status_code == 200
        path = f"{base}/members/{joiner['id']}"

        assert owner.delete(path).status_code == 204
        assert membership_row(db, community["id"], joiner["id"]).status == "REMOVED"
        assert notice_count(db, joiner["id"], "community_removed") == 1

        # Access ends at once, the history row stays, and there is no way back in.
        assert member.get(f"{base}/members").status_code == 403
        assert member.get(base).json()["viewer_role"] is None
        assert owner.get(base).json()["member_count"] == 1
        assert member.post(f"{base}/join").status_code == 403

        # Repeating changes nothing and sends no second notice.
        assert owner.delete(path).status_code == 204
        assert notice_count(db, joiner["id"], "community_removed") == 1
        assert notice_count(db, me["id"], "community_removed") == 0


def test_remove_member_rejects_bad_requests(auth, account):
    owner, db = auth
    me = sign_in(owner, account)
    community = create_community(owner)
    base = f"/api/communities/{community['slug']}"
    member_user = add_member(community["slug"], account)
    quitter = add_member(community["slug"], account)
    stranger = new_user(account)
    membership_row(db, community["id"], quitter["id"]).status = "LEFT"
    db.commit()

    # The owner cannot remove themselves.
    assert owner.delete(f"{base}/members/{me['id']}").status_code == 409
    assert membership_row(db, community["id"], me["id"]).role == "OWNER"

    # Never joined, or already left: not found. Unknown user: not found.
    assert owner.delete(f"{base}/members/{stranger['id']}").status_code == 404
    assert owner.delete(f"{base}/members/{quitter['id']}").status_code == 404
    assert owner.delete(f"{base}/members/999999999").status_code == 404
    assert membership_row(db, community["id"], quitter["id"]).status == "LEFT"
    assert owner.delete(f"/api/communities/no-such-community/members/{member_user['id']}").status_code == 404

    # Bad IDs, bad origin.
    for bad_id in (0, 2147483648):
        assert owner.delete(f"{base}/members/{bad_id}").status_code == 422
    response = owner.delete(
        f"{base}/members/{member_user['id']}", headers={"Origin": "https://untrusted.example"}
    )
    assert response.status_code == 403

    # Only the owner may remove, and only when logged in.
    with TestClient(app, base_url="https://testserver") as other:
        assert other.delete(f"{base}/members/{member_user['id']}").status_code == 401
        sign_in(other, other_account(account))
        assert other.delete(f"{base}/members/{member_user['id']}").status_code == 403
    assert membership_row(db, community["id"], member_user["id"]).status == "ACTIVE"


def test_transfer_ownership(auth, account):
    owner, db = auth
    me = sign_in(owner, account)
    community = create_community(owner)
    base = f"/api/communities/{community['slug']}"

    with TestClient(app, base_url="https://testserver") as heir:
        successor = sign_in(heir, other_account(account))
        assert heir.post(f"{base}/join").status_code == 200

        response = owner.post(f"{base}/transfer-ownership", json={"user_id": successor["id"]})
        assert response.status_code == 200, response.text
        body = response.json()
        # The answer is what the old owner now sees.
        assert body["owner_id"] == successor["id"]
        assert body["owner_username"] == successor["username"]
        assert body["viewer_role"] == "MEMBER"
        assert body["member_count"] == 2

        # Exactly one owner, in the database too.
        db.expire_all()
        assert db.get(Community, community["id"]).owner_id == successor["id"]
        roles = dict(db.execute(
            select(CommunityMember.user_id, CommunityMember.role).where(
                CommunityMember.community_id == community["id"]
            )
        ).all())
        assert roles == {me["id"]: "MEMBER", successor["id"]: "OWNER"}
        assert notice_count(db, successor["id"], "community_owner_transferred") == 1
        assert notice_count(db, me["id"], "community_owner_transferred") == 0

        # The powers moved with the title.
        assert owner.patch(base, json={"name": "Old owner"}).status_code == 403
        assert heir.patch(base, json={"name": "New owner"}).status_code == 200
        assert heir.post(f"{base}/leave").status_code == 409
        assert owner.post(
            f"{base}/transfer-ownership", json={"user_id": successor["id"]}
        ).status_code == 403

        # The old owner may now leave.
        assert owner.post(f"{base}/leave").status_code == 204
        assert heir.get(base).json()["member_count"] == 1


def test_transfer_rejects_ineligible_targets(auth, account):
    owner, db = auth
    me = sign_in(owner, account)
    community = create_community(owner)
    path = f"/api/communities/{community['slug']}/transfer-ownership"

    dormant = add_member(community["slug"], account)
    quitter = add_member(community["slug"], account)
    banned = add_member(community["slug"], account)
    stranger = new_user(account)
    membership_row(db, community["id"], quitter["id"]).status = "LEFT"
    db.commit()
    membership_row(db, community["id"], banned["id"]).status = "REMOVED"
    db.commit()
    db.get(User, dormant["id"]).is_active = False
    db.commit()

    # Disabled account, left, removed, never joined, and yourself: all conflicts.
    for target in (dormant, quitter, banned, stranger):
        response = owner.post(path, json={"user_id": target["id"]})
        assert response.status_code == 409, response.text
    assert owner.post(path, json={"user_id": me["id"]}).status_code == 409
    assert owner.post(path, json={"user_id": 999999999}).status_code == 404

    db.expire_all()
    assert db.get(Community, community["id"]).owner_id == me["id"]
    assert membership_row(db, community["id"], me["id"]).role == "OWNER"


def test_transfer_needs_the_owner_login_and_origin(auth, account):
    owner, db = auth
    me = sign_in(owner, account)
    community = create_community(owner)
    base = f"/api/communities/{community['slug']}"
    path = f"{base}/transfer-ownership"

    with TestClient(app, base_url="https://testserver") as member:
        joiner = sign_in(member, other_account(account))
        assert member.post(f"{base}/join").status_code == 200
        assert member.post(path, json={"user_id": joiner["id"]}).status_code == 403

    with TestClient(app, base_url="https://testserver") as anonymous:
        assert anonymous.post(path, json={"user_id": joiner["id"]}).status_code == 401

    response = owner.post(
        path, json={"user_id": joiner["id"]}, headers={"Origin": "https://untrusted.example"}
    )
    assert response.status_code == 403
    missing = owner.post(
        "/api/communities/no-such-community/transfer-ownership", json={"user_id": joiner["id"]}
    )
    assert missing.status_code == 404

    db.expire_all()
    assert db.get(Community, community["id"]).owner_id == me["id"]


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"user_id": "2"},
        {"user_id": 0},
        {"user_id": 2147483648},
        {"user_id": 2, "role": "OWNER"},
    ],
)
def test_transfer_rejects_invalid_payload(auth, account, payload):
    owner, _ = auth
    sign_in(owner, account)
    community = create_community(owner)

    response = owner.post(f"/api/communities/{community['slug']}/transfer-ownership", json=payload)

    assert response.status_code == 422, response.text
    

def upload_png(client):
    image = BytesIO()
    Image.new("RGB", (4, 3), "red").save(image, format="PNG")
    response = client.post(
        "/api/media", files={"file": ("pic.png", image.getvalue(), "image/png")}
    )
    assert response.status_code == 201, response.text
    return response.json()


def add_friendship(db, first_id, second_id):
    low, high = sorted((first_id, second_id))
    db.add(Friendship(user_a_id=low, user_b_id=high))
    db.commit()


def test_member_publishes_a_community_post(auth, account):
    owner, db = auth
    sign_in(owner, account)
    community = create_community(owner)
    base = f"/api/communities/{community['slug']}"

    with TestClient(app, base_url="https://testserver") as member:
        author = sign_in(member, other_account(account))
        assert member.post(f"{base}/join").status_code == 200

        response = member.post(
            "/api/posts", json={"body": "Hello community", "community_id": community["id"]}
        )
        assert response.status_code == 201, response.text
        post = response.json()
        assert post["community_id"] == community["id"]
        assert post["author_id"] == author["id"]
        db.expire_all()
        assert db.get(Post, post["id"]).community_id == community["id"]

        # A normal post stays personal, and the owner can publish too.
        personal = member.post("/api/posts", json={"body": "Just friends"}).json()
        assert personal["community_id"] is None
        response = owner.post(
            "/api/posts", json={"body": "Welcome", "community_id": community["id"]}
        )
        assert response.status_code == 201

        # A post can never move between personal and community scope.
        response = member.patch(f"/api/posts/{post['id']}", json={"body": "Edited", "community_id": None})
        assert response.status_code == 422
        response = member.patch(
            f"/api/posts/{personal['id']}", json={"body": "Edited", "community_id": community["id"]}
        )
        assert response.status_code == 422


def test_community_post_needs_active_membership_and_a_valid_community(auth, account):
    owner, db = auth
    sign_in(owner, account)
    community = create_community(owner)
    base = f"/api/communities/{community['slug']}"
    payload = {"body": "Hello", "community_id": community["id"]}

    with TestClient(app, base_url="https://testserver") as other, \
            TestClient(app, base_url="https://testserver") as anonymous:
        user = sign_in(other, other_account(account))
        assert other.post("/api/posts", json=payload).status_code == 403  # not a member yet
        assert other.post(f"{base}/join").status_code == 200
        assert other.post("/api/posts", json=payload).status_code == 201

        assert other.post(f"{base}/leave").status_code == 204
        assert other.post("/api/posts", json=payload).status_code == 403
        assert other.post(f"{base}/join").status_code == 200
        assert owner.delete(f"{base}/members/{user['id']}").status_code == 204
        assert other.post("/api/posts", json=payload).status_code == 403

        assert other.post("/api/posts", json={"body": "Hi", "community_id": 999999999}).status_code == 404
        for bad_id in (0, -1, 2147483648):
            response = other.post("/api/posts", json={"body": "Hi", "community_id": bad_id})
            assert response.status_code == 422, bad_id
        assert anonymous.post("/api/posts", json=payload).status_code == 401
        response = owner.post("/api/posts", json=payload, headers={"Origin": "https://untrusted.example"})
        assert response.status_code == 403

        # An archived community takes no new posts.
        assert owner.delete(base).status_code == 204
        assert owner.post("/api/posts", json=payload).status_code == 404

    count = db.scalar(select(func.count()).select_from(Post).where(Post.community_id == community["id"]))
    assert count == 1  # only the post made while a member


def test_community_posts_are_readable_by_members_only(auth, account):
    owner, db = auth
    sign_in(owner, account)
    community = create_community(owner)
    base = f"/api/communities/{community['slug']}"

    with TestClient(app, base_url="https://testserver") as author_c, \
            TestClient(app, base_url="https://testserver") as friend_c, \
            TestClient(app, base_url="https://testserver") as stranger_c:
        author = sign_in(author_c, other_account(account))
        friend = sign_in(friend_c, other_account(account))
        sign_in(stranger_c, other_account(account))
        add_friendship(db, author["id"], friend["id"])
        assert author_c.post(f"{base}/join").status_code == 200

        image = upload_png(author_c)
        post = author_c.post(
            "/api/posts",
            json={"body": "Members only", "media_ids": [image["id"]], "community_id": community["id"]},
        ).json()
        personal = author_c.post("/api/posts", json={"body": "For friends"}).json()
        post_path = f"/api/posts/{post['id']}"

        def can_read(client):
            return [
                client.get(post_path).status_code,
                client.get(f"{post_path}/comments").status_code,
                client.get(image["url"]).status_code,
            ]

        # Members can read; a friend of the author who is not a member cannot.
        assert can_read(author_c) == [200, 200, 200]
        assert can_read(owner) == [200, 200, 200]
        assert can_read(friend_c) == [404, 404, 404]
        assert can_read(stranger_c) == [404, 404, 404]
        assert friend_c.post(f"{post_path}/comments", json={"body": "hi"}).status_code == 404
        assert friend_c.put(f"{post_path}/like").status_code == 404
        assert friend_c.delete(f"{post_path}/like").status_code == 404

        # The old rule for personal posts is unchanged.
        assert friend_c.get(f"/api/posts/{personal['id']}").status_code == 200
        assert stranger_c.get(f"/api/posts/{personal['id']}").status_code == 404

        # Joining opens everything, including comments and likes.
        assert friend_c.post(f"{base}/join").status_code == 200
        assert can_read(friend_c) == [200, 200, 200]
        assert friend_c.post(f"{post_path}/comments", json={"body": "hi"}).status_code == 201
        assert friend_c.put(f"{post_path}/like").status_code == 200

        # Community posts stay out of the personal list, the feed and profile pages.
        listed = [item["id"] for item in author_c.get("/api/posts").json()]
        assert personal["id"] in listed and post["id"] not in listed
        feed = author_c.get("/api/feed?type=post").json()["items"]
        feed_ids = [item["id"] for item in feed if item["kind"] == "POST"]
        assert personal["id"] in feed_ids and post["id"] not in feed_ids
        content = friend_c.get(f"/api/users/{author['id']}/content?type=post").json()["items"]
        content_ids = [item["id"] for item in content]
        assert personal["id"] in content_ids and post["id"] not in content_ids

        # Leaving closes access at once; the uploader keeps their own image preview.
        assert friend_c.post(f"{base}/leave").status_code == 204
        assert can_read(friend_c) == [404, 404, 404]
        assert friend_c.put(f"{post_path}/like").status_code == 404
        assert author_c.post(f"{base}/leave").status_code == 204
        assert author_c.get(post_path).status_code == 404
        assert author_c.get(image["url"]).status_code == 200

        # The post stays for the members who remain, until the community is archived.
        assert can_read(owner) == [200, 200, 200]
        assert owner.delete(base).status_code == 204
        assert can_read(owner) == [404, 404, 404]
        
def test_community_post_list_is_members_only_and_paginated(auth, account):
    owner, db = auth
    sign_in(owner, account)
    community = create_community(owner)
    base = f"/api/communities/{community['slug']}"
    path = f"{base}/posts"
    payload = {"community_id": community["id"]}

    with TestClient(app, base_url="https://testserver") as member, \
            TestClient(app, base_url="https://testserver") as outsider, \
            TestClient(app, base_url="https://testserver") as anonymous:
        author = sign_in(member, other_account(account))
        sign_in(outsider, other_account(account))
        assert member.post(f"{base}/join").status_code == 200

        made = []
        for text in ("first", "second", "third"):
            response = member.post("/api/posts", json={"body": text, **payload})
            assert response.status_code == 201, response.text
            made.append(response.json()["id"])
        personal = member.post("/api/posts", json={"body": "personal"}).json()
        newest = owner.post("/api/posts", json={"body": "welcome", **payload}).json()

        body = member.get(path).json()
        assert [p["id"] for p in body["items"]] == [newest["id"], *reversed(made)]
        assert personal["id"] not in [p["id"] for p in body["items"]]
        assert body["total"] == 4
        item = body["items"][-1]
        assert item["community_id"] == community["id"]
        assert item["author_username"] == author["username"]
        assert {"like_count", "liked_by_me", "comment_count", "media"} <= set(item)

        first = member.get(f"{path}?page=1&limit=3").json()
        assert (first["total"], first["has_more"], len(first["items"])) == (4, True, 3)
        second = member.get(f"{path}?page=2&limit=3").json()
        assert (second["has_more"], len(second["items"])) == (False, 1)
        empty = member.get(f"{path}?page=3&limit=3").json()
        assert (empty["items"], empty["total"], empty["has_more"]) == ([], 4, False)

        # Members only, and only for a community that exists.
        assert outsider.get(path).status_code == 403
        assert anonymous.get(path).status_code == 401
        assert owner.get("/api/communities/no-such-community/posts").status_code == 404
        for query in ("page=0", "limit=0", "limit=101"):
            assert member.get(f"{path}?{query}").status_code == 422

        # A former member's posts stay with their name, but access is gone.
        assert member.post(f"{base}/leave").status_code == 204
        assert member.get(path).status_code == 403
        remaining = owner.get(path).json()["items"]
        assert made[0] in [p["id"] for p in remaining]
        assert remaining[-1]["author_username"] == author["username"]

    assert owner.delete(base).status_code == 204
    assert owner.get(path).status_code == 404


def test_community_post_edit_and_delete_rules(auth, account):
    owner, db = auth
    sign_in(owner, account)
    community = create_community(owner)
    base = f"/api/communities/{community['slug']}"

    with TestClient(app, base_url="https://testserver") as author_c, \
            TestClient(app, base_url="https://testserver") as peer_c, \
            TestClient(app, base_url="https://testserver") as stranger_c:
        sign_in(author_c, other_account(account))
        sign_in(peer_c, other_account(account))
        sign_in(stranger_c, other_account(account))
        for client in (author_c, peer_c):
            assert client.post(f"{base}/join").status_code == 200

        def publish(text):
            response = author_c.post(
                "/api/posts", json={"body": text, "community_id": community["id"]}
            )
            assert response.status_code == 201, response.text
            return response.json()["id"]

        first, second, third = publish("one"), publish("two"), publish("three")

        # Only the author edits.
        response = author_c.patch(f"/api/posts/{first}", json={"body": "one, edited"})
        assert response.status_code == 200, response.text
        assert response.json()["body"] == "one, edited"
        assert response.json()["community_id"] == community["id"]
        for client in (owner, peer_c, stranger_c):
            assert client.patch(f"/api/posts/{first}", json={"body": "hijack"}).status_code == 403

        # Deleting: the author, or the community owner. Nobody else.
        assert peer_c.delete(f"/api/posts/{first}").status_code == 403
        assert stranger_c.delete(f"/api/posts/{first}").status_code == 403
        assert owner.delete(f"/api/posts/{first}").status_code == 204
        assert author_c.delete(f"/api/posts/{second}").status_code == 204
        db.expire_all()
        assert db.get(Post, first) is None
        assert db.get(Post, second) is None

        # The owner's power stops at this community's posts.
        personal = author_c.post("/api/posts", json={"body": "personal"}).json()["id"]
        assert owner.delete(f"/api/posts/{personal}").status_code == 403

        # A former member can no longer edit or delete; the owner still can.
        assert author_c.post(f"{base}/leave").status_code == 204
        assert author_c.patch(f"/api/posts/{third}", json={"body": "late edit"}).status_code == 403
        assert author_c.delete(f"/api/posts/{third}").status_code == 403
        db.expire_all()
        assert db.get(Post, third) is not None
        assert owner.delete(f"/api/posts/{third}").status_code == 204

        # In an archived community nothing can be edited or deleted.
        assert author_c.post(f"{base}/join").status_code == 200
        fourth = publish("four")
        assert owner.delete(base).status_code == 204
        assert author_c.patch(f"/api/posts/{fourth}", json={"body": "x"}).status_code == 404
        assert author_c.delete(f"/api/posts/{fourth}").status_code == 404
        assert owner.delete(f"/api/posts/{fourth}").status_code == 404


def test_owner_may_delete_community_comments(auth, account):
    owner, db = auth
    sign_in(owner, account)
    community = create_community(owner)
    base = f"/api/communities/{community['slug']}"

    with TestClient(app, base_url="https://testserver") as author_c, \
            TestClient(app, base_url="https://testserver") as peer_c:
        sign_in(author_c, other_account(account))
        sign_in(peer_c, other_account(account))
        for client in (author_c, peer_c):
            assert client.post(f"{base}/join").status_code == 200

        post = author_c.post(
            "/api/posts", json={"body": "talk", "community_id": community["id"]}
        ).json()["id"]

        def comment(client, text, post_id=post):
            response = client.post(f"/api/posts/{post_id}/comments", json={"body": text})
            assert response.status_code == 201, response.text
            return response.json()["id"]

        mine, theirs, extra = comment(author_c, "mine"), comment(peer_c, "theirs"), comment(author_c, "extra")

        # Another member cannot delete someone else's comment; the owner can.
        assert peer_c.delete(f"/api/comments/{mine}").status_code == 403
        assert owner.delete(f"/api/comments/{mine}").status_code == 204
        assert peer_c.delete(f"/api/comments/{theirs}").status_code == 204

        # After leaving, the author cannot touch the comment; the owner still can.
        assert author_c.post(f"{base}/leave").status_code == 204
        assert author_c.delete(f"/api/comments/{extra}").status_code == 404
        assert owner.delete(f"/api/comments/{extra}").status_code == 204
        assert owner.get(f"/api/posts/{post}/comments").json() == []

        # The owner's power stops at community posts.
        personal = author_c.post("/api/posts", json={"body": "personal"}).json()["id"]
        note = comment(author_c, "private", personal)
        assert owner.delete(f"/api/comments/{note}").status_code == 403
        
        
@pytest.mark.parametrize("action", ["join", "remove", "transfer", "archive"])
def test_notification_failure_rolls_back_the_change(auth, account, action, monkeypatch):
    from app.notifications import notify as real_notify

    _, db = auth

    def failing_notify(*args, **kwargs):
        real_notify(*args, **kwargs)
        raise RuntimeError("notification failed")

    with TestClient(app, base_url="https://testserver", raise_server_exceptions=False) as owner, \
            TestClient(app, base_url="https://testserver", raise_server_exceptions=False) as member:
        me = sign_in(owner, account)
        other = sign_in(member, other_account(account))
        community = create_community(owner)
        base = f"/api/communities/{community['slug']}"
        if action != "join":
            assert member.post(f"{base}/join").status_code == 200

        monkeypatch.setattr("app.communities.notify", failing_notify)
        if action == "join":
            response = member.post(f"{base}/join")
        elif action == "remove":
            response = owner.delete(f"{base}/members/{other['id']}")
        elif action == "transfer":
            response = owner.post(f"{base}/transfer-ownership", json={"user_id": other["id"]})
        else:
            response = owner.delete(base)
        assert response.status_code == 500

    # Production closes the request's session, which rolls back anything uncommitted.
    # The shared test session stays open, so do that here, then check nothing remains.
    db.rollback()
    db.expire_all()
    row = db.get(Community, community["id"])
    assert row.archived_at is None
    assert row.owner_id == me["id"]
    states = {
        m.user_id: (m.role, m.status)
        for m in db.scalars(
            select(CommunityMember).where(CommunityMember.community_id == community["id"])
        )
    }
    expected = {me["id"]: ("OWNER", "ACTIVE")}
    if action != "join":
        expected[other["id"]] = ("MEMBER", "ACTIVE")
    assert states == expected
    kind = {
        "join": "community_joined",
        "remove": "community_removed",
        "transfer": "community_owner_transferred",
        "archive": "community_archived",
    }[action]
    assert db.scalar(select(func.count()).select_from(Notification).where(Notification.kind == kind)) == 0

# --- Logical account deletion (admin) -------------------------------------


def delete_account(admin, password, user_id):
    response = admin.request("DELETE", f"/api/admin/users/{user_id}", json={"current_password": password})
    assert response.status_code == 204, response.text


def test_deleting_the_owner_passes_the_community_to_the_oldest_member(auth, account):
    from tests.test_admin import promote

    admin, db = auth
    admin_id = sign_in(admin, account)["id"]
    promote(db, admin_id)
    with (
        TestClient(app, base_url="https://testserver") as owner,
        TestClient(app, base_url="https://testserver") as first,
        TestClient(app, base_url="https://testserver") as second,
    ):
        owner_id = sign_in(owner, other_account(account))["id"]
        first_id = sign_in(first, other_account(account))["id"]
        sign_in(second, other_account(account))
        slug = create_community(owner)["slug"]
        assert first.post(f"/api/communities/{slug}/join").status_code == 200
        assert second.post(f"/api/communities/{slug}/join").status_code == 200

        delete_account(admin, account["password"], owner_id)

        body = first.get(f"/api/communities/{slug}").json()
        assert body["owner_id"] == first_id
        assert body["viewer_role"] == "OWNER"
        assert body["member_count"] == 2
        db.expire_all()
        old = db.scalar(select(CommunityMember).where(CommunityMember.user_id == owner_id))
        assert (old.role, old.status) == ("MEMBER", "LEFT")
        notices = [n for n in first.get("/api/notifications").json() if n["kind"] == "community_owner_transferred"]
        assert len(notices) == 1 and notices[0]["resource_id"] == body["id"]
        # The new owner has full powers: the old owner is no longer a member.
        assert first.delete(f"/api/communities/{slug}/members/{owner_id}").status_code == 404


def test_deleting_a_sole_owner_archives_the_community(auth, account):
    from tests.test_admin import promote

    admin, db = auth
    admin_id = sign_in(admin, account)["id"]
    promote(db, admin_id)
    with TestClient(app, base_url="https://testserver") as owner:
        owner_id = sign_in(owner, other_account(account))["id"]
        community = create_community(owner)

        delete_account(admin, account["password"], owner_id)

        assert admin.get(f"/api/communities/{community['slug']}").status_code == 404
        db.expire_all()
        row = db.get(Community, community["id"])
        assert row.archived_at is not None and row.owner_id == owner_id


def test_deleting_a_member_removes_them_from_count_and_roster(auth, account):
    from tests.test_admin import promote

    admin, db = auth
    admin_id = sign_in(admin, account)["id"]
    promote(db, admin_id)
    with (
        TestClient(app, base_url="https://testserver") as owner,
        TestClient(app, base_url="https://testserver") as member,
    ):
        sign_in(owner, other_account(account))
        member_id = sign_in(member, other_account(account))["id"]
        slug = create_community(owner)["slug"]
        assert member.post(f"/api/communities/{slug}/join").status_code == 200

        delete_account(admin, account["password"], member_id)

        assert owner.get(f"/api/communities/{slug}").json()["member_count"] == 1
        roster = owner.get(f"/api/communities/{slug}/members").json()
        assert member_id not in [m["user_id"] for m in roster["items"]]
        assert roster["total"] == 1


def test_community_notification_kinds_can_be_muted(auth, account):
    client, _ = auth
    sign_in(client, account)
    settings = client.get("/api/notifications/settings").json()
    for kind in ("community_joined", "community_removed", "community_owner_transferred", "community_archived"):
        assert settings[kind] is True
    response = client.patch("/api/notifications/settings", json={"community_joined": False})
    assert response.status_code == 200, response.text
    assert response.json()["community_joined"] is False
