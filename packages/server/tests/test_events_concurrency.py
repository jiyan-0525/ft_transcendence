from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from threading import Event as ThreadEvent, Lock
from time import monotonic, sleep

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select, text

from app import events as events_module
from app.database import SessionLocal
from app.main import app
from app.models import Event, EventParticipant, User
from tests.test_events import (
    create_event,
    other_account,
    sign_in,
)

from tests.test_auth import account  # noqa: F401

@pytest.fixture
def real_event_clients(account):
    accounts = [
        account,
        other_account(account),
        other_account(account),
    ]
    emails = [item["email"] for item in accounts]

    with ExitStack() as stack:
        clients = [
            stack.enter_context(
                TestClient(app, base_url="https://testserver")
            )
            for _ in accounts
        ]

        try:
            for client, credentials in zip(clients, accounts):
                sign_in(client, credentials)

            event = create_event(clients[0], capacity=1)
            yield clients, event

        finally:
            # Clean only accounts created by this fixture.
            # The existing conftest also isolates the entire test run.
            with SessionLocal() as db:
                user_ids = list(
                    db.scalars(
                        select(User.id).where(User.email.in_(emails))
                    )
                )

                if user_ids:
                    db.execute(
                        delete(Event).where(
                            Event.organizer_id.in_(user_ids)
                        )
                    )
                    db.execute(
                        delete(User).where(User.id.in_(user_ids))
                    )
                    db.commit()



# test event locking for race conditions by 
# simulating two users request same event at the same time 
# & same user request in two tabs
@pytest.mark.parametrize("same_user", [False, True])
def test_concurrent_rsvp(
    real_event_clients,
    monkeypatch,
    same_user,
):
    clients, event = real_event_clients
    first_client = clients[1]
    second_client = clients[2]

    if same_user:
        # Simulate the same account in two browser tabs.
        second_client.cookies.clear()
        second_client.cookies.update(first_client.cookies)

    path = f"/api/events/{event['id']}/rsvp"

    first_count_reached = ThreadEvent()
    release_first = ThreadEvent()
    counter_lock = Lock()
    holder = {}
    calls = 0

    original_count = events_module.confirmed_count

    def paused_count(db, event_id):
        nonlocal calls

        count = original_count(db, event_id)

        with counter_lock:
            calls += 1
            is_first = calls == 1

        if is_first:
            holder["pid"] = db.scalar(
                text("SELECT pg_backend_pid()")
            )
            first_count_reached.set()

            if not release_first.wait(timeout=10):
                raise RuntimeError("Timed out waiting to release RSVP")

        return count

    monkeypatch.setattr(
        events_module,
        "confirmed_count",
        paused_count,
    )

    def second_is_waiting_on_first():
        with SessionLocal() as db:
            return db.scalar(
                text(
                    """
                    SELECT EXISTS (
                        SELECT 1
                        FROM pg_stat_activity
                        WHERE :holder = ANY(pg_blocking_pids(pid))
                    )
                    """
                ),
                {"holder": holder["pid"]},
            )

    with ThreadPoolExecutor(max_workers=2) as pool:
        first_future = pool.submit(first_client.post, path)

        try:
            assert first_count_reached.wait(timeout=5), (
                "First request did not reach the capacity check"
            )

            second_future = pool.submit(second_client.post, path)

            # Prove the requests overlap and PostgreSQL blocks the second.
            deadline = monotonic() + 5
            blocked = False

            while monotonic() < deadline:
                if second_is_waiting_on_first():
                    blocked = True
                    break
                sleep(0.01)

            assert blocked, (
                "Second RSVP did not wait for the first event lock"
            )

        finally:
            release_first.set()

        first = first_future.result(timeout=10)
        second = second_future.result(timeout=10)

    assert first.status_code == 201, first.text

    if same_user:
        assert second.status_code == 200, second.text
    else:
        assert second.status_code == 409, second.text

    with SessionLocal() as db:
        going = db.scalar(
            select(func.count(EventParticipant.id)).where(
                EventParticipant.event_id == event["id"],
                EventParticipant.status == "GOING",
            )
        )

        total = db.scalar(
            select(func.count(EventParticipant.id)).where(
                EventParticipant.event_id == event["id"],
            )
        )

        assert going == 1
        assert total == 1

    detail = clients[0].get(
        f"/api/events/{event['id']}"
    ).json()

    assert detail["confirmed_count"] == 1
    assert detail["remaining_places"] == 0