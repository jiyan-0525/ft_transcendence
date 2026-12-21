"""Organizer permissions, atomic notifications, media lifecycle and real races."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import UTC, datetime, timedelta, timezone
from io import BytesIO
from threading import Event as ThreadEvent, Lock
from time import monotonic, sleep
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import delete, func, select, text

from app import event_management as management
from app import events as event_routes
from app.config import settings
from app.database import SessionLocal
from app.main import app
from app.models import Event, EventParticipant, MediaFile, Notification, User
from tests.mailbox import verify_account
from tests.test_auth import auth, account, credentials  # noqa: F401


def login(client, details):
    response = client.post("/api/auth/register", json=details)
    assert response.status_code == 201, response.text
    verify_account(client, details["email"])
    response = client.post("/api/auth/login", json=credentials(details))
    assert response.status_code == 200, response.text
    return response.json()


def details():
    suffix = uuid4().hex
    return {"email": suffix + "@example.com", "username": "event_" + suffix,
            "password": "Aa1!aaaa"}


def create(client, **changes):
    start = datetime.now(UTC) + timedelta(days=3)
    body = dict(title="Meetup", description="Event details", location="Heilbronn",
                starts_at=start.isoformat(), ends_at=(start + timedelta(hours=2)).isoformat(), capacity=5)
    body.update(changes)
    response = client.post("/api/events", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def register(client, event):
    response = client.post(f"/api/events/{event['id']}/rsvp")
    assert response.status_code == 201, response.text
    return response.json()


def notices(db, event_id, kind=None):
    stmt = select(Notification).where(Notification.resource_id == event_id,
                                      Notification.kind.in_(["event_updated", "event_cancelled", "event_removed"]))
    if kind:
        stmt = stmt.where(Notification.kind == kind)
    return list(db.scalars(stmt.order_by(Notification.id)))


@pytest.fixture(autouse=True)
def temporary_images(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "media_root", tmp_path / "uploads")


@pytest.fixture
def people(auth, account):
    owner, db = auth
    with ExitStack() as stack:
        clients = [owner] + [stack.enter_context(TestClient(app, base_url="https://testserver"))
                             for _ in range(3)]
        users = [login(client, account if index == 0 else details())
                 for index, client in enumerate(clients)]
        yield clients, users, db


def test_update_notifies_only_confirmed_other_attendees(people):
    clients, users, db = people
    owner, first, withdrawn, stranger = clients
    event = create(owner)
    for client in (owner, first, withdrawn):
        register(client, event)
    assert withdrawn.delete(f"/api/events/{event['id']}/rsvp").status_code == 204

    response = owner.patch(f"/api/events/{event['id']}", json={"location": "Augsburg"})
    assert response.status_code == 200, response.text
    assert response.json()["location"] == "Augsburg"
    assert response.json()["title"] == "Meetup"
    assert db.get(Event, event["id"]).location == "Augsburg"

    items = notices(db, event["id"])
    assert [(item.recipient_id, item.kind) for item in items] == [(users[1]["id"], "event_updated")]
    assert items[0].actor_id == users[0]["id"]
    assert items[0].read_at is None
    inbox = first.get("/api/notifications").json()
    assert any(item["id"] == items[0].id and item["resource_id"] == event["id"] for item in inbox)
    assert first.get("/api/notifications/unread-count").json()["unread_count"] == 1
    assert first.post(f"/api/notifications/{items[0].id}/read").status_code == 204
    assert first.get("/api/notifications/unread-count").json()["unread_count"] == 0
    assert stranger.post(f"/api/notifications/{items[0].id}/read").status_code == 404

    # Actual no-op (including the same instant in another timezone) sends nothing.
    previous_updated_at = response.json()["updated_at"]
    same_start = datetime.fromisoformat(event["starts_at"]).astimezone(
        timezone(timedelta(hours=1))).isoformat()
    response = owner.patch(f"/api/events/{event['id']}", json={"location": "Augsburg", "starts_at": same_start})
    assert response.status_code == 200
    assert datetime.fromisoformat(response.json()["updated_at"]) == datetime.fromisoformat(previous_updated_at)
    assert len(notices(db, event["id"])) == 1


@pytest.mark.parametrize("body", [
    {}, {"title": None}, {"title": "  "}, {"capacity": 0}, {"capacity": True},
    {"organizer_id": 1}, {"community_id": 1}, {"status": "CANCELLED"},
    {"starts_at": "2030-01-01T10:00:00"}, {"cover_media_id": -1},
])
def test_invalid_updates_leave_event_and_inbox_unchanged(people, body):
    clients, _, db = people
    event = create(clients[0])
    register(clients[1], event)
    response = clients[0].patch(f"/api/events/{event['id']}", json=body)
    assert response.status_code == 422, response.text
    row = db.get(Event, event["id"])
    assert row.title == "Meetup" and row.status == "SCHEDULED" and row.capacity == 5
    assert notices(db, event["id"]) == []


def test_capacity_and_partial_time_validation(people):
    clients, _, db = people
    event = create(clients[0])
    register(clients[1], event)
    register(clients[2], event)
    path = f"/api/events/{event['id']}"
    assert clients[0].patch(path, json={"capacity": 1}).status_code == 409
    assert clients[0].patch(path, json={"ends_at": event["starts_at"]}).status_code == 422
    assert clients[0].patch(path, json={"starts_at": (datetime.now(UTC)-timedelta(days=1)).isoformat()}).status_code == 422
    assert db.get(Event, event["id"]).capacity == 5
    assert notices(db, event["id"]) == []
    response = clients[0].patch(path, json={"capacity": 2})
    assert response.status_code == 200
    assert response.json()["remaining_places"] == 0


@pytest.mark.parametrize("role", ["USER", "MODERATOR", "ADMIN"])
def test_other_platform_roles_have_no_organizer_powers(people, role):
    clients, users, db = people
    event = create(clients[0])
    register(clients[2], event)
    db.get(User, users[1]["id"]).role = role
    db.commit()
    other = clients[1]
    path = f"/api/events/{event['id']}"
    assert other.patch(path, json={"title": "Forged"}).status_code == 403
    assert other.post(path + "/cancel").status_code == (403 if role == "USER" else 422)
    assert other.get(path + "/participants").status_code == 403
    assert other.delete(path + f"/participants/{users[2]['id']}").status_code == 403
    assert notices(db, event["id"]) == []


def test_participants_pagination_history_and_private_fields(people):
    clients, users, _ = people
    event = create(clients[0])
    for client in clients[1:]:
        register(client, event)
    path = f"/api/events/{event['id']}/participants"
    one = clients[0].get(path + "?limit=2").json()
    two = clients[0].get(path + "?page=2&limit=2").json()
    assert one["total"] == two["total"] == 3
    assert one["has_more"] is True and two["has_more"] is False
    assert {item["user_id"] for item in one["items"] + two["items"]} == {u["id"] for u in users[1:]}
    assert set(one["items"][0]) == {"user_id", "public_id", "username", "avatar_url", "status", "created_at", "updated_at"}
    assert clients[1].delete(f"/api/events/{event['id']}/rsvp").status_code == 204
    assert clients[0].get(path).json()["total"] == 2
    history = clients[0].get(path + "?status=CANCELLED").json()
    assert history["total"] == 1 and history["items"][0]["user_id"] == users[1]["id"]
    assert clients[0].get(path + "?limit=101").status_code == 422
    assert clients[0].get(path + "?status=INVALID").status_code == 422


def test_remove_releases_place_notifies_once_and_prevents_reentry(people):
    clients, users, db = people
    event = create(clients[0], capacity=1)
    register(clients[1], event)
    path = f"/api/events/{event['id']}"
    target = path + f"/participants/{users[1]['id']}"
    assert clients[0].delete(target).status_code == 204
    assert clients[0].delete(target).status_code == 204
    assert clients[1].post(path + "/rsvp").status_code == 403
    assert clients[1].delete(path + "/rsvp").status_code == 204
    assert clients[1].post(path + "/rsvp").status_code == 403
    history = clients[0].get(path + "/participants?status=REMOVED").json()
    assert history["items"][0]["user_id"] == users[1]["id"]
    assert len(notices(db, event["id"], "event_removed")) == 1
    assert notices(db, event["id"])[0].recipient_id == users[1]["id"]
    register(clients[2], event)
    assert clients[0].get(path).json()["confirmed_count"] == 1
    assert clients[0].delete(path + f"/participants/{users[3]['id']}").status_code == 404


def test_cancellation_retains_history_and_notifies_only_current_attendees(people):
    clients, users, db = people
    event = create(clients[0])
    for client in clients[:3]:
        register(client, event)
    path = f"/api/events/{event['id']}"
    assert clients[2].delete(path + "/rsvp").status_code == 204
    response = clients[0].post(path + "/cancel", json={"reason": "Weather"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "CANCELLED" and body["cancellation_reason"] == "Weather"
    assert body["cancelled_at"] and body["confirmed_count"] == 0
    assert body["my_rsvp_status"] == "CANCELLED"
    assert body["rsvp_blocked_reason"] == "EVENT_CANCELLED"
    assert clients[1].get(path).status_code == 200
    assert clients[1].get("/api/events?scope=registered").json()["items"][0]["id"] == event["id"]
    assert clients[1].post(path + "/rsvp").status_code == 409
    assert clients[0].patch(path, json={"title": "Changed"}).status_code == 409
    assert clients[0].post(path + "/cancel", json={"reason": "Duplicate"}).json()["cancellation_reason"] == "Weather"
    items = notices(db, event["id"])
    assert [(n.kind, n.recipient_id) for n in items] == [("event_cancelled", users[1]["id"])]
    assert clients[0].get(path + "/participants?status=CANCELLED").json()["total"] == 3


def test_started_event_is_readable_but_not_mutable(people):
    clients, users, db = people
    event = create(clients[0])
    register(clients[1], event)
    row = db.get(Event, event["id"])
    row.starts_at = datetime.now(UTC) - timedelta(minutes=5)
    db.commit()
    path = f"/api/events/{event['id']}"
    assert clients[0].patch(path, json={"location": "Elsewhere"}).status_code == 409
    assert clients[0].post(path + "/cancel").status_code == 409
    assert clients[0].delete(path + f"/participants/{users[1]['id']}").status_code == 409
    assert clients[0].get(path + "/participants").status_code == 200
    assert notices(db, event["id"]) == []


def test_auth_origin_and_missing_resources(people):
    clients, users, _ = people
    owner = clients[0]
    event = create(owner)
    path = f"/api/events/{event['id']}"
    writes = [("PATCH", path, {"title": "Changed"}), ("POST", path + "/cancel", None),
              ("DELETE", path + f"/participants/{users[1]['id']}", None)]
    for method, url, body in writes:
        assert owner.request(method, url, json=body, headers={"Origin": "https://evil.example"}).status_code == 403
    with TestClient(app, base_url="https://testserver") as anonymous:
        for method, url, body in writes:
            assert anonymous.request(method, url, json=body).status_code == 401
        assert anonymous.get(path + "/participants").status_code == 401
    for method, suffix, body in [("PATCH", "", {"title": "Changed"}), ("POST", "/cancel", None),
                                  ("GET", "/participants", None), ("DELETE", "/participants/1", None)]:
        assert owner.request(method, "/api/events/2147483647" + suffix, json=body).status_code == 404
        assert owner.request(method, "/api/events/0" + suffix, json=body).status_code == 422
    assert owner.post(path + "/cancel", json={"reason": "x"*501}).status_code == 422


def upload(client):
    image = BytesIO()
    Image.new("RGB", (3, 3), "blue").save(image, format="PNG")
    response = client.post("/api/media", files={"file": ("cover.png", image.getvalue(), "image/png")})
    assert response.status_code == 201, response.text
    return response.json()


def test_cover_replacement_release_and_cancellation_retention(people):
    clients, _, db = people
    old, new = upload(clients[0]), upload(clients[0])
    foreign = upload(clients[1])
    event = create(clients[0], cover_media_id=old["id"])
    path = f"/api/events/{event['id']}"
    assert clients[0].patch(path, json={"cover_media_id": foreign["id"]}).status_code == 404
    assert db.get(Event, event["id"]).cover_media_id == old["id"]
    response = clients[0].patch(path, json={"cover_media_id": new["id"]})
    assert response.status_code == 200
    assert db.get(MediaFile, old["id"]).unreferenced_since is not None
    assert db.get(MediaFile, new["id"]).unreferenced_since is None
    assert clients[1].get(new["url"]).status_code == 200
    assert clients[0].patch(path, json={"cover_media_id": None}).status_code == 200
    assert db.get(MediaFile, new["id"]).unreferenced_since is not None

    # A cover shared with another event must not be released.
    second = create(clients[0], cover_media_id=old["id"])
    assert clients[0].patch(path, json={"cover_media_id": old["id"]}).status_code == 200
    assert clients[0].patch(path, json={"cover_media_id": None}).status_code == 200
    assert db.get(MediaFile, old["id"]).unreferenced_since is None
    assert clients[0].post(f"/api/events/{second['id']}/cancel").status_code == 200
    assert db.get(MediaFile, old["id"]).unreferenced_since is None
    assert clients[1].get(old["url"]).status_code == 200


@pytest.fixture
def real_people():
    """Independent request transactions; auth's shared Session cannot test races."""
    accounts = [details() for _ in range(3)]
    with ExitStack() as stack:
        clients = [stack.enter_context(TestClient(app, base_url="https://testserver")) for _ in accounts]
        try:
            users = [login(client, data) for client, data in zip(clients, accounts)]
            yield clients, users
        finally:
            with SessionLocal() as db:
                ids = list(db.scalars(select(User.id).where(User.email.in_([a["email"] for a in accounts]))))
                if ids:
                    db.execute(delete(Event).where(Event.organizer_id.in_(ids)))
                    db.execute(delete(User).where(User.id.in_(ids)))
                    db.commit()


@pytest.mark.parametrize("operation", ["update", "cancel", "remove"])
def test_notification_failure_rolls_back_domain_change(real_people, monkeypatch, operation):
    clients, users = real_people
    owner, attendee, _ = clients
    event = create(owner)
    register(attendee, event)
    original_notify = management.notify

    def failing_notify(*args, **kwargs):
        original_notify(*args, **kwargs)
        raise RuntimeError("Injected notification failure")

    monkeypatch.setattr(management, "notify", failing_notify)
    path = f"/api/events/{event['id']}"
    with TestClient(app, base_url="https://testserver", raise_server_exceptions=False) as failing:
        failing.cookies.update(owner.cookies)
        if operation == "update":
            response = failing.patch(path, json={"title": "Must roll back"})
        elif operation == "cancel":
            response = failing.post(path + "/cancel")
        else:
            response = failing.delete(path + f"/participants/{users[1]['id']}")
    assert response.status_code == 500
    with SessionLocal() as db:
        row = db.get(Event, event["id"])
        assert row.title == "Meetup" and row.status == "SCHEDULED" and row.cancelled_at is None
        assert db.scalar(select(EventParticipant.status).where(
            EventParticipant.event_id == event["id"], EventParticipant.user_id == users[1]["id"])) == "GOING"
        assert notices(db, event["id"]) == []


def wait_for_blocking(holder_pid):
    deadline = monotonic() + 5
    while monotonic() < deadline:
        with SessionLocal() as db:
            if db.scalar(text("SELECT EXISTS (SELECT 1 FROM pg_stat_activity WHERE :pid = ANY(pg_blocking_pids(pid)))"),
                         {"pid": holder_pid}):
                return
        sleep(0.01)
    raise AssertionError("Second request did not wait for the first event lock")


@pytest.mark.parametrize("operation", ["shrink", "cancel", "remove", "cancel_twice"])
def test_management_serializes_with_other_requests(real_people, monkeypatch, operation):
    clients, users = real_people
    owner, attendee, newcomer = clients
    event = create(owner, capacity=2)
    register(attendee, event)
    path = f"/api/events/{event['id']}"
    entered, release = ThreadEvent(), ThreadEvent()
    guard = Lock()
    holder = {}
    first = True

    def pause(db):
        nonlocal first
        with guard:
            should_pause = first
            first = False
        if should_pause:
            holder["pid"] = db.scalar(text("SELECT pg_backend_pid()"))
            entered.set()
            if not release.wait(10):
                raise RuntimeError("Timed out waiting for transaction release")

    if operation == "shrink":
        original = management.confirmed_count
        def held_count(db, event_id):
            result = original(db, event_id)
            pause(db)
            return result
        monkeypatch.setattr(management, "confirmed_count", held_count)
        first_request = lambda: owner.patch(path, json={"capacity": 1})
        second_request = lambda: newcomer.post(path + "/rsvp")
        expected = (200, 409)
    elif operation == "remove":
        original = management.notify
        def held_notify(db, *args, **kwargs):
            pause(db)
            return original(db, *args, **kwargs)
        monkeypatch.setattr(management, "notify", held_notify)
        first_request = lambda: owner.delete(path + f"/participants/{users[1]['id']}")
        second_request = lambda: attendee.post(path + "/rsvp")
        expected = (204, 403)
    else:
        original = management.notify_attendees
        def held_notifications(db, *args, **kwargs):
            pause(db)
            return original(db, *args, **kwargs)
        monkeypatch.setattr(management, "notify_attendees", held_notifications)
        first_request = lambda: owner.post(path + "/cancel")
        if operation == "cancel_twice":
            newcomer.cookies.clear()
            newcomer.cookies.update(owner.cookies)
            second_request = lambda: newcomer.post(path + "/cancel")
            expected = (200, 200)
        else:
            second_request = lambda: newcomer.post(path + "/rsvp")
            expected = (200, 409)

    with ThreadPoolExecutor(max_workers=2) as pool:
        first_future = pool.submit(first_request)
        try:
            assert entered.wait(5), "First request did not enter the locked operation"
            second_future = pool.submit(second_request)
            wait_for_blocking(holder["pid"])
        finally:
            release.set()
        first_response, second_response = first_future.result(10), second_future.result(10)
    assert first_response.status_code == expected[0], first_response.text
    assert second_response.status_code == expected[1], second_response.text

    with SessionLocal() as db:
        row = db.get(Event, event["id"])
        count = db.scalar(select(func.count(EventParticipant.id)).where(
            EventParticipant.event_id == event["id"], EventParticipant.status == "GOING"))
        assert count <= row.capacity
        if operation in ("cancel", "cancel_twice"):
            assert row.status == "CANCELLED" and count == 0
            assert len(notices(db, event["id"], "event_cancelled")) == 1
        elif operation == "remove":
            assert count == 0 and len(notices(db, event["id"], "event_removed")) == 1
        else:
            assert count == row.capacity == 1


def test_event_and_notification_survive_new_sessions(real_people):
    clients, users = real_people
    event = create(clients[0])
    register(clients[1], event)
    assert clients[0].patch(f"/api/events/{event['id']}", json={"location": "New location"}).status_code == 200
    with TestClient(app, base_url="https://testserver") as reopened:
        reopened.cookies.update(clients[1].cookies)
        assert reopened.get(f"/api/events/{event['id']}").json()["location"] == "New location"
        inbox = reopened.get("/api/notifications").json()
        assert any(n["kind"] == "event_updated" and n["resource_id"] == event["id"] for n in inbox)


@pytest.mark.parametrize("operation", ["shrink", "cancel", "remove"])
def test_rsvp_commits_before_waiting_management(real_people, monkeypatch, operation):
    clients, users = real_people
    owner, attendee, newcomer = clients
    event = create(owner, capacity=2)
    register(attendee, event)
    path = f"/api/events/{event['id']}"
    entered, release = ThreadEvent(), ThreadEvent()
    holder = {}
    original = event_routes.confirmed_count

    def held_count(db, event_id):
        result = original(db, event_id)
        holder["pid"] = db.scalar(text("SELECT pg_backend_pid()"))
        entered.set()
        if not release.wait(10):
            raise RuntimeError("Timed out waiting for RSVP release")
        return result

    monkeypatch.setattr(event_routes, "confirmed_count", held_count)
    if operation == "shrink":
        manage = lambda: owner.patch(path, json={"capacity": 1})
        expected = 409
    elif operation == "cancel":
        manage = lambda: owner.post(path + "/cancel")
        expected = 200
    else:
        manage = lambda: owner.delete(path + f"/participants/{users[2]['id']}")
        expected = 204

    with ThreadPoolExecutor(max_workers=2) as pool:
        signup = pool.submit(newcomer.post, path + "/rsvp")
        try:
            assert entered.wait(5)
            manager = pool.submit(manage)
            wait_for_blocking(holder["pid"])
        finally:
            release.set()
        signup_response, managed_response = signup.result(10), manager.result(10)
    assert signup_response.status_code == 201, signup_response.text
    assert managed_response.status_code == expected, managed_response.text
    with SessionLocal() as db:
        row = db.get(Event, event["id"])
        count = db.scalar(select(func.count(EventParticipant.id)).where(
            EventParticipant.event_id == event["id"], EventParticipant.status == "GOING"))
        if operation == "shrink":
            assert count == row.capacity == 2
            assert notices(db, event["id"]) == []
        elif operation == "cancel":
            assert count == 0 and row.status == "CANCELLED"
            assert {n.recipient_id for n in notices(db, event["id"], "event_cancelled")} == {u["id"] for u in users[1:]}
        else:
            assert count == 1
            assert db.scalar(select(EventParticipant.status).where(
                EventParticipant.event_id == event["id"], EventParticipant.user_id == users[2]["id"])) == "REMOVED"
            assert len(notices(db, event["id"], "event_removed")) == 1
