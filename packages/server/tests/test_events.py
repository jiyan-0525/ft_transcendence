from datetime import datetime, timedelta, UTC
from io import BytesIO
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import func, select

from app.config import settings
from app.main import app
from app.media_lifecycle import collect_unused
from app.models import Event, MediaFile, User, EventParticipant
from tests.mailbox import verify_account
from tests.test_auth import auth, account, credentials  # noqa: F401


@pytest.fixture(autouse=True)
def image_storage(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "media_root", tmp_path / "uploads")


def sign_in(client, account):
    response = client.post("/api/auth/register", json=account)
    assert response.status_code == 201, response.text

    verify_account(client, account["email"])

    response = client.post(
        "/api/auth/login",
        json=credentials(account),
    )
    assert response.status_code == 200, response.text
    return response.json()


def event_payload(**changes):
    starts_at = datetime.now(UTC) + timedelta(days=2)

    body = {
        "title": "Weekend Meetup",
        "description": "Meet other students.",
        "location": "Heilbronn",
        "starts_at": starts_at.isoformat(),
        "ends_at": (starts_at + timedelta(hours=2)).isoformat(),
        "capacity": 20,
        "cover_media_id": None,
    }
    body.update(changes)
    return body


def event_count(db):
    return db.scalar(select(func.count()).select_from(Event))


def upload_image(client):
    image = BytesIO()
    Image.new("RGB", (4, 3), "red").save(image, format="PNG")

    response = client.post(
        "/api/media",
        files={"file": ("cover.png", image.getvalue(), "image/png")},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_create_event_persists_data(auth, account):
    client, db = auth
    me = sign_in(client, account)
    before = event_count(db)
    payload = event_payload()

    response = client.post("/api/events", json=payload)

    assert response.status_code == 201, response.text
    body = response.json()

    assert body["organizer_id"] == me["id"]
    assert body["organizer_username"] == me["username"]
    assert body["status"] == "SCHEDULED"
    assert body["confirmed_count"] == 0
    assert body["remaining_places"] == 20
    assert body["is_organizer"] is True
    assert body["my_rsvp_status"] is None
    assert body["can_rsvp"] is True
    assert body["rsvp_blocked_reason"] is None
    assert body["cover_url"] is None
    assert body["cancelled_at"] is None

    # Check the database, not just the HTTP response.
    row = db.get(Event, body["id"])
    assert row is not None
    assert row.organizer_id == me["id"]
    assert row.title == payload["title"]
    assert row.description == payload["description"]
    assert row.location == payload["location"]
    assert row.capacity == payload["capacity"]
    assert row.starts_at == datetime.fromisoformat(payload["starts_at"])
    assert row.ends_at == datetime.fromisoformat(payload["ends_at"])
    assert event_count(db) == before + 1

    # One organizer can create multiple events.
    second = client.post("/api/events", json=event_payload())
    assert second.status_code == 201, second.text
    assert second.json()["id"] != body["id"]
    assert event_count(db) == before + 2


def test_create_event_requires_login(auth):
    client, db = auth
    before = event_count(db)

    response = client.post("/api/events", json=event_payload())

    assert response.status_code == 401
    assert event_count(db) == before


def test_create_event_rejects_untrusted_origin(auth, account):
    client, db = auth
    sign_in(client, account)
    before = event_count(db)

    response = client.post(
        "/api/events",
        json=event_payload(),
        headers={"Origin": "https://untrusted.example"},
    )

    assert response.status_code == 403
    assert event_count(db) == before


@pytest.mark.parametrize(
    "case",
    [
        "blank_title",
        "zero_capacity",
        "boolean_capacity",
        "past_start",
        "invalid_time_order",
        "missing_timezone",
        "forged_organizer",
        "community_field",
    ],
)
def test_create_event_rejects_invalid_input(auth, account, case):
    client, db = auth
    sign_in(client, account)
    before = event_count(db)
    payload = event_payload()

    if case == "blank_title":
        payload["title"] = "   "
    elif case == "zero_capacity":
        payload["capacity"] = 0
    elif case == "boolean_capacity":
        payload["capacity"] = True
    elif case == "past_start":
        payload["starts_at"] = (
            datetime.now(UTC) - timedelta(days=1)
        ).isoformat()
    elif case == "invalid_time_order":
        payload["ends_at"] = payload["starts_at"]
    elif case == "missing_timezone":
        payload["starts_at"] = (
            datetime.now(UTC) + timedelta(days=2)
        ).replace(tzinfo=None).isoformat()
    elif case == "forged_organizer":
        payload["organizer_id"] = 123
    elif case == "community_field":
        payload["community_id"] = 1

    response = client.post("/api/events", json=payload)

    assert response.status_code == 422, response.text
    assert event_count(db) == before


def test_event_cover_ownership_and_read_access(auth, account):
    owner, db = auth
    sign_in(owner, account)

    cover = upload_image(owner)
    private_image = upload_image(owner)

    response = owner.post(
        "/api/events",
        json=event_payload(cover_media_id=cover["id"]),
    )
    assert response.status_code == 201, response.text

    body = response.json()
    row = db.get(Event, body["id"])
    assert row.cover_media_id == cover["id"]
    assert body["cover_url"] == cover["url"]

    db.refresh(db.get(MediaFile, cover["id"]))
    assert db.get(MediaFile, cover["id"]).unreferenced_since is None

    with TestClient(app, base_url="https://testserver") as other:
        # Anonymous visitors cannot read the cover.
        assert other.get(cover["url"]).status_code == 401

        suffix = uuid4().hex
        sign_in(
            other,
            {
                **account,
                "email": f"{suffix}@example.com",
                "username": f"user_{suffix}",
            },
        )

        # No friendship or community membership is needed.
        assert other.get(cover["url"]).status_code == 200

        # An unattached upload remains private.
        assert other.get(private_image["url"]).status_code == 404

        before = event_count(db)

        # Reading someone's image does not grant binding permission.
        response = other.post(
            "/api/events",
            json=event_payload(cover_media_id=cover["id"]),
        )
        assert response.status_code == 404
        assert event_count(db) == before

    missing_id = db.scalar(select(func.max(MediaFile.id))) + 1
    before = event_count(db)

    response = owner.post(
        "/api/events",
        json=event_payload(cover_media_id=missing_id),
    )
    assert response.status_code == 404
    assert event_count(db) == before


def test_cleanup_preserves_event_cover(auth, account, monkeypatch):
    client, db = auth
    sign_in(client, account)
    monkeypatch.setattr(settings, "media_unused_hours", 24)

    cover = upload_image(client)
    unused = upload_image(client)

    response = client.post(
        "/api/events",
        json=event_payload(cover_media_id=cover["id"]),
    )
    assert response.status_code == 201, response.text

    cover_row = db.get(MediaFile, cover["id"])
    unused_row = db.get(MediaFile, unused["id"])

    cover_path = settings.media_root / cover_row.storage_key
    unused_path = settings.media_root / unused_row.storage_key

    # Even a stale cleanup marker must not override a valid reference.
    old = datetime.now(UTC) - timedelta(days=2)
    cover_row.unreferenced_since = old
    unused_row.unreferenced_since = old
    db.commit()

    collect_unused(db)
    db.expire_all()

    assert db.get(MediaFile, cover["id"]) is not None
    assert cover_path.is_file()
    assert client.get(cover["url"]).status_code == 200

    assert db.get(MediaFile, unused["id"]) is None
    assert not unused_path.exists()


def create_event(client, **changes):
    response = client.post(
        "/api/events",
        json=event_payload(**changes),
    )
    assert response.status_code == 201, response.text
    return response.json()


def other_account(account):
    suffix = uuid4().hex
    return {
        **account,
        "email": f"{suffix}@example.com",
        "username": f"user_{suffix}",
    }


def test_event_detail_is_visible_to_other_users(auth, account):
    owner, db = auth
    me = sign_in(owner, account)
    event = create_event(owner)

    response = owner.get(f"/api/events/{event['id']}")
    assert response.status_code == 200
    assert response.json()["is_organizer"] is True

    with TestClient(app, base_url="https://testserver") as other:
        sign_in(other, other_account(account))

        # Users are not friends and have not joined any community.
        response = other.get(f"/api/events/{event['id']}")

        assert response.status_code == 200, response.text
        body = response.json()

        assert body["id"] == event["id"]
        assert body["organizer_id"] == me["id"]
        assert body["is_organizer"] is False
        assert body["confirmed_count"] == 0
        assert body["remaining_places"] == 20
        assert body["my_rsvp_status"] is None
        assert body["can_rsvp"] is True

        # Public event details must not expose account credentials.
        assert "email" not in body
        assert "password_hash" not in body

    missing_id = db.scalar(select(func.max(Event.id))) + 1
    assert owner.get(f"/api/events/{missing_id}").status_code == 404


@pytest.mark.parametrize(
    "path",
    ["/api/events", "/api/events/1"],
)
def test_event_reads_require_login(auth, path):
    client, _ = auth

    response = client.get(path)

    assert response.status_code == 401


@pytest.mark.parametrize(
    "path",
    [
        "/api/events/0",
        "/api/events/2147483648",
        "/api/events?page=0",
        "/api/events?limit=101",
    ],
)
def test_event_reads_reject_invalid_parameters(auth, account, path):
    client, _ = auth
    sign_in(client, account)

    response = client.get(path)

    assert response.status_code == 422


def test_event_list_pagination_sorting_and_filters(auth, account):
    owner, db = auth
    sign_in(owner, account)

    def at_day(day):
        start = datetime.now(UTC) + timedelta(days=day)
        return {
            "starts_at": start.isoformat(),
            "ends_at": (start + timedelta(hours=2)).isoformat(),
        }

    # Create in a different order from the expected start-time order.
    late = create_event(owner, title="Late", **at_day(6))
    early = create_event(owner, title="Early", **at_day(2))
    middle = create_event(owner, title="Middle", **at_day(4))

    with TestClient(app, base_url="https://testserver") as other:
        sign_in(other, other_account(account))
        own = create_event(other, title="Other user's event", **at_day(3))

        first = other.get("/api/events?page=1&limit=2")
        assert first.status_code == 200
        first = first.json()

        assert first["total"] == 4
        assert first["page"] == 1
        assert first["limit"] == 2
        assert first["has_more"] is True
        assert [item["id"] for item in first["items"]] == [
            early["id"],
            own["id"],
        ]

        second = other.get("/api/events?page=2&limit=2").json()

        assert second["total"] == 4
        assert second["has_more"] is False
        assert [item["id"] for item in second["items"]] == [
            middle["id"],
            late["id"],
        ]

        mine = other.get("/api/events?scope=organized").json()
        assert mine["total"] == 1
        assert mine["items"][0]["id"] == own["id"]

        registered = other.get("/api/events?scope=registered").json()
        assert registered["total"] == 0
        assert registered["items"] == []

        empty = other.get("/api/events?page=3&limit=2").json()
        assert empty["total"] == 4
        assert empty["items"] == []
        assert empty["has_more"] is False

    # Cancel directly in the database to test filtering.
    row = db.get(Event, late["id"])
    row.status = "CANCELLED"
    row.cancelled_at = datetime.now(UTC)
    db.commit()

    cancelled = owner.get("/api/events?status=CANCELLED").json()
    assert cancelled["total"] == 1
    assert cancelled["items"][0]["id"] == late["id"]

    scheduled = owner.get("/api/events?status=SCHEDULED").json()
    assert scheduled["total"] == 3
    assert late["id"] not in {
        item["id"] for item in scheduled["items"]
    }


@pytest.mark.parametrize(
    "registration_status,expected_count,can_rsvp,reason",
    [
        ("GOING", 1, False, "ALREADY_REGISTERED"),
        ("CANCELLED", 0, True, None),
        ("REMOVED", 0, False, "REMOVED_BY_ORGANIZER"),
    ],
)
def test_event_reads_use_real_registration_state(
    auth,
    account,
    registration_status,
    expected_count,
    can_rsvp,
    reason,
):
    owner, db = auth
    sign_in(owner, account)
    event = create_event(owner, capacity=2)

    with TestClient(app, base_url="https://testserver") as other:
        attendee = sign_in(other, other_account(account))

        # RSVP endpoints are not implemented yet.
        # Seed the database to test the GET calculations independently.
        db.add(
            EventParticipant(
                event_id=event["id"],
                user_id=attendee["id"],
                status=registration_status,
            )
        )
        db.commit()

        detail = other.get(f"/api/events/{event['id']}").json()
        assert detail["confirmed_count"] == expected_count
        assert detail["remaining_places"] == 2 - expected_count
        assert detail["my_rsvp_status"] == registration_status
        assert detail["can_rsvp"] is can_rsvp
        assert detail["rsvp_blocked_reason"] == reason

        # Registration history stays visible after withdrawal or removal.
        response = other.get("/api/events?scope=registered")
        assert response.status_code == 200
        listed = response.json()

        assert listed["total"] == 1
        assert listed["items"][0] == detail


def test_disabled_organizer_events_are_hidden(auth, account):
    owner, db = auth
    organizer = sign_in(owner, account)
    event = create_event(owner)

    with TestClient(app, base_url="https://testserver") as other:
        sign_in(other, other_account(account))

        db.get(User, organizer["id"]).is_active = False
        db.commit()

        response = other.get(f"/api/events/{event['id']}")
        assert response.status_code == 404

        response = other.get("/api/events")
        assert response.status_code == 200
        assert response.json()["total"] == 0


def test_rsvp_repeat_withdraw_and_rejoin(auth, account):
    client, db = auth
    me = sign_in(client, account)
    event = create_event(client, capacity=2)
    path = f"/api/events/{event['id']}/rsvp"

    # Organizers may explicitly register too.
    response = client.post(path)
    assert response.status_code == 201, response.text
    assert response.json()["confirmed_count"] == 1
    assert response.json()["remaining_places"] == 1
    assert response.json()["my_rsvp_status"] == "GOING"

    registration = db.scalar(
        select(EventParticipant).where(
            EventParticipant.event_id == event["id"],
            EventParticipant.user_id == me["id"],
        )
    )
    registration_id = registration.id
    assert registration.status == "GOING"

    # Repeated clicks do not create another registration.
    response = client.post(path)
    assert response.status_code == 200
    assert response.json()["confirmed_count"] == 1

    assert client.delete(path).status_code == 204

    detail = client.get(f"/api/events/{event['id']}").json()
    assert detail["confirmed_count"] == 0
    assert detail["remaining_places"] == 2
    assert detail["my_rsvp_status"] == "CANCELLED"
    assert detail["can_rsvp"] is True

    assert client.delete(path).status_code == 204

    response = client.post(path)
    assert response.status_code == 201
    assert response.json()["confirmed_count"] == 1

    db.refresh(registration)
    assert registration.id == registration_id
    assert registration.status == "GOING"

    count = db.scalar(
        select(func.count(EventParticipant.id)).where(
            EventParticipant.event_id == event["id"],
            EventParticipant.user_id == me["id"],
        )
    )
    assert count == 1


def test_full_event_and_withdrawal_release_place(auth, account):
    owner, db = auth
    organizer = sign_in(owner, account)
    event = create_event(owner, capacity=1)
    path = f"/api/events/{event['id']}/rsvp"

    assert owner.post(path).status_code == 201

    with TestClient(app, base_url="https://testserver") as other:
        attendee = sign_in(other, other_account(account))

        detail = other.get(f"/api/events/{event['id']}").json()
        assert detail["can_rsvp"] is False
        assert detail["rsvp_blocked_reason"] == "EVENT_FULL"

        assert other.post(path).status_code == 409

        # A failed attempt must not leave a registration behind.
        assert db.scalar(
            select(EventParticipant.id).where(
                EventParticipant.event_id == event["id"],
                EventParticipant.user_id == attendee["id"],
            )
        ) is None

        assert owner.delete(path).status_code == 204
        assert other.post(path).status_code == 201

        # Another withdrawal by the owner cannot cancel someone else.
        assert owner.delete(path).status_code == 204

        detail = other.get(f"/api/events/{event['id']}").json()
        assert detail["confirmed_count"] == 1
        assert detail["my_rsvp_status"] == "GOING"

        owner_registration = db.scalar(
            select(EventParticipant).where(
                EventParticipant.event_id == event["id"],
                EventParticipant.user_id == organizer["id"],
            )
        )
        assert owner_registration.status == "CANCELLED"


@pytest.mark.parametrize("state", ["cancelled", "started"])
@pytest.mark.parametrize("method", ["POST", "DELETE"])
def test_closed_event_rejects_registration_changes(
    auth, account, state, method
):
    client, db = auth
    me = sign_in(client, account)
    event = create_event(client)

    registration = EventParticipant(
        event_id=event["id"],
        user_id=me["id"],
        status="GOING",
    )
    db.add(registration)

    row = db.get(Event, event["id"])
    if state == "cancelled":
        row.status = "CANCELLED"
        row.cancelled_at = datetime.now(UTC)
    else:
        row.starts_at = datetime.now(UTC) - timedelta(hours=1)

    db.commit()

    response = client.request(
        method,
        f"/api/events/{event['id']}/rsvp",
    )

    assert response.status_code == 409
    db.refresh(registration)
    assert registration.status == "GOING"


def test_removed_user_cannot_rejoin_or_erase_removal(auth, account):
    client, db = auth
    me = sign_in(client, account)
    event = create_event(client)
    path = f"/api/events/{event['id']}/rsvp"

    registration = EventParticipant(
        event_id=event["id"],
        user_id=me["id"],
        status="REMOVED",
    )
    db.add(registration)
    db.commit()

    assert client.post(path).status_code == 403
    assert client.delete(path).status_code == 204

    db.refresh(registration)
    assert registration.status == "REMOVED"

    # Withdrawal must not allow bypassing an organizer's removal.
    assert client.post(path).status_code == 403


@pytest.mark.parametrize("method", ["POST", "DELETE"])
def test_rsvp_requires_login_and_trusted_origin(auth, account, method):
    client, db = auth
    sign_in(client, account)
    event = create_event(client)
    path = f"/api/events/{event['id']}/rsvp"

    response = client.request(
        method,
        path,
        headers={"Origin": "https://untrusted.example"},
    )
    assert response.status_code == 403

    assert client.post("/api/auth/logout").status_code == 204
    assert client.request(method, path).status_code == 401

    assert db.scalar(
        select(func.count(EventParticipant.id)).where(
            EventParticipant.event_id == event["id"],
        )
    ) == 0


@pytest.mark.parametrize("method", ["POST", "DELETE"])
def test_rsvp_missing_event_and_invalid_ids(auth, account, method):
    client, db = auth
    sign_in(client, account)

    missing_id = (
        db.scalar(select(func.max(Event.id))) or 0
    ) + 1

    assert client.request(
        method, f"/api/events/{missing_id}/rsvp"
    ).status_code == 404

    for invalid_id in (0, 2147483648):
        assert client.request(
            method, f"/api/events/{invalid_id}/rsvp"
        ).status_code == 422