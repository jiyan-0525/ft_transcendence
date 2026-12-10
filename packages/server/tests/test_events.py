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
from app.models import Event, MediaFile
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