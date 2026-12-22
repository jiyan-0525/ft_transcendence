"""Race tests for communities: two real requests collide inside PostgreSQL.

Each test freezes the FIRST request after it changed data but before it
commits (it still holds its locks), starts the SECOND request, proves the
second one is waiting on the first, then lets both finish and checks the result.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from threading import Event as ThreadEvent, Lock
from time import monotonic, sleep
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select, text

from app import communities as communities_module
from app.database import SessionLocal
from app.main import app
from app.models import Community, CommunityMember, Post, User
from tests.test_auth import account  # noqa: F401
from tests.test_events import other_account, sign_in

# Check these against: grep -n "@router" app/posts.py app/comments.py
LIKE = "/api/posts/{post_id}/like"
COMMENTS = "/api/posts/{post_id}/comments"
TRANSFER_KEY = "user_id"


@pytest.fixture
def world(account):
    """Real (committed) data: owner, a joined member, and a stranger."""
    accounts = [account, other_account(account), other_account(account)]
    emails = [item["email"] for item in accounts]
    with ExitStack() as stack:
        owner, member, stranger = [
            stack.enter_context(TestClient(app, base_url="https://testserver"))
            for _ in accounts
        ]
        try:
            for client, credentials in zip((owner, member, stranger), accounts):
                sign_in(client, credentials)
            created = owner.post(
                "/api/communities",
                json={
                    "name": f"Race {uuid4().hex[:8]}",
                    "description": "race test",
                    "visibility": "PUBLIC",
                },
            )
            assert created.status_code == 201, created.text
            community = created.json()
            joined = member.post(f"/api/communities/{community['slug']}/join")
            assert joined.status_code in (200, 201), joined.text
            yield SimpleNamespace(
                owner=owner,
                member=member,
                stranger=stranger,
                community=community,
                slug=community["slug"],
                cid=community["id"],
                owner_id=owner.get("/api/auth/me").json()["id"],
                member_id=member.get("/api/auth/me").json()["id"],
                stranger_id=stranger.get("/api/auth/me").json()["id"],
            )
        finally:
            # Remove only what this fixture created (posts first: FK RESTRICT).
            with SessionLocal() as db:
                user_ids = list(
                    db.scalars(select(User.id).where(User.email.in_(emails)))
                )
                if user_ids:
                    db.execute(delete(Post).where(Post.author_id.in_(user_ids)))
                    db.execute(
                        delete(CommunityMember).where(
                            CommunityMember.user_id.in_(user_ids)
                        )
                    )
                    db.execute(
                        delete(Community).where(Community.owner_id.in_(user_ids))
                    )
                    db.execute(delete(User).where(User.id.in_(user_ids)))
                    db.commit()


class Pause:
    """Freezes the first call of communities.notify (data changed, not committed)."""

    def __init__(self, monkeypatch):
        self.reached = ThreadEvent()
        self.go = ThreadEvent()
        self.pid = None
        self._calls = 0
        self._lock = Lock()
        original = communities_module.notify

        def paused_notify(db, *args, **kwargs):
            result = original(db, *args, **kwargs)
            with self._lock:
                self._calls += 1
                first = self._calls == 1
            if first:
                self.pid = db.scalar(text("SELECT pg_backend_pid()"))
                self.reached.set()
                if not self.go.wait(timeout=10):
                    raise RuntimeError("Timed out waiting to release the request")
            return result

        monkeypatch.setattr(communities_module, "notify", paused_notify)


def is_waiting_on(holder_pid):
    with SessionLocal() as db:
        return db.scalar(
            text(
                "SELECT EXISTS (SELECT 1 FROM pg_stat_activity "
                "WHERE :holder = ANY(pg_blocking_pids(pid)))"
            ),
            {"holder": holder_pid},
        )


def collide(pause, first_call, second_call):
    """Run first_call, freeze it, start second_call, prove it waits, finish both."""
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(first_call)
        try:
            assert pause.reached.wait(timeout=5), "First request never reached the pause"
            second = pool.submit(second_call)
            deadline = monotonic() + 5
            while not is_waiting_on(pause.pid):
                assert monotonic() < deadline, (
                    "Second request did not wait for the first one"
                )
                sleep(0.01)
        finally:
            pause.go.set()
        return first.result(timeout=10), second.result(timeout=10)


def memberships(community_id):
    with SessionLocal() as db:
        rows = db.execute(
            select(CommunityMember.user_id, CommunityMember.role, CommunityMember.status)
            .where(CommunityMember.community_id == community_id)
        ).all()
    return {user_id: (role, status) for user_id, role, status in rows}


def post_count(community_id):
    with SessionLocal() as db:
        return db.scalar(
            select(func.count(Post.id)).where(Post.community_id == community_id)
        )


def test_same_user_joining_twice_at_once(world, monkeypatch):
    # Rule: two tabs joining at the same moment end with ONE active membership.
    pause = Pause(monkeypatch)
    path = f"/api/communities/{world.slug}/join"
    with TestClient(app, base_url="https://testserver") as second_tab:
        second_tab.cookies.update(world.stranger.cookies)
        first, second = collide(
            pause,
            lambda: world.stranger.post(path),
            lambda: second_tab.post(path),
        )
    assert first.status_code < 300, first.text
    assert second.status_code < 300, second.text
    assert memberships(world.cid)[world.stranger_id] == ("MEMBER", "ACTIVE")


def test_transfer_beats_a_simultaneous_leave(world, monkeypatch):
    # Rule: the new owner cannot leave while becoming owner; always ONE active owner.
    pause = Pause(monkeypatch)
    transfer, leave = collide(
        pause,
        lambda: world.owner.post(
            f"/api/communities/{world.slug}/transfer-ownership",
            json={TRANSFER_KEY: world.member_id},
        ),
        lambda: world.member.post(f"/api/communities/{world.slug}/leave"),
    )
    assert transfer.status_code in (200, 204), transfer.text
    assert leave.status_code == 409, leave.text  # owners cannot leave
    assert memberships(world.cid) == {
        world.owner_id: ("MEMBER", "ACTIVE"),
        world.member_id: ("OWNER", "ACTIVE"),
    }


def test_archive_beats_a_simultaneous_post(world, monkeypatch):
    # Rule: nothing can be posted into a community once it is archived.
    pause = Pause(monkeypatch)
    archived, attempt = collide(
        pause,
        lambda: world.owner.delete(f"/api/communities/{world.slug}"),
        lambda: world.member.post(
            "/api/posts", json={"body": "Too late", "community_id": world.cid}
        ),
    )
    assert archived.status_code == 204, archived.text
    assert attempt.status_code == 404, attempt.text
    assert post_count(world.cid) == 0


@pytest.mark.parametrize("write", ["post", "like", "comment"])
def test_removal_beats_a_simultaneous_write(world, monkeypatch, write):
    # Rule: once an owner removes a member, none of their writes can slip through.
    existing = world.owner.post(
        "/api/posts", json={"body": "Hello", "community_id": world.cid}
    ).json()["id"]
    writes = {
        "post": lambda: world.member.post(
            "/api/posts", json={"body": "Too late", "community_id": world.cid}
        ),
        "like": lambda: world.member.put(LIKE.format(post_id=existing)),
        "comment": lambda: world.member.post(
            COMMENTS.format(post_id=existing), json={"body": "Too late"}
        ),
    }
    pause = Pause(monkeypatch)
    removed, attempt = collide(
        pause,
        lambda: world.owner.delete(
            f"/api/communities/{world.slug}/members/{world.member_id}"
        ),
        writes[write],
    )
    assert removed.status_code == 204, removed.text
    assert attempt.status_code == 403, attempt.text
    assert memberships(world.cid)[world.member_id][1] == "REMOVED"
    assert post_count(world.cid) == 1  # only the owner's post exists