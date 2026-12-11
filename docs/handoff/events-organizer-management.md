# Event organizer management

This increment builds on the existing `events.py` / `event_schemas.py`, five
create/read/RSVP routes, `Event` and `EventParticipant` models, and migration
`d570659fcbb8`. It adds no tables, dependencies, frontend changes or migrations.
Events are independent of communities and friendships.

## Routes

| Method | Route | Response |
|---|---|---|
| PATCH | `/api/events/{event_id}` | Updated `EventRead`, 200 |
| POST | `/api/events/{event_id}/cancel` | Cancelled `EventRead`, 200 |
| GET | `/api/events/{event_id}/participants` | Paginated roster, 200 |
| DELETE | `/api/events/{event_id}/participants/{user_id}` | Empty response, 204 |

Every route requires the existing authenticated, verified, active session. Only
the event organizer may perform these operations. ADMIN/MODERATOR do not gain
organizer powers in this increment. Non-organizers receive 403, including roster
reads. Mutations also use the existing trusted-Origin check. Unknown events or
events whose organizer is inactive return 404. IDs use positive 32-bit integers.

## Partial updates

Example: `{"location":"Augsburg","capacity":20}`.

Allowed fields: title, description, location, starts_at, ends_at, capacity,
cover_media_id. The limits match event creation. Extra fields, an empty body,
and null values for required fields return 422. `{"cover_media_id":null}` removes
the cover. Omitting a field preserves its value. Timestamps require offsets;
the complete merged interval is validated, so editing just one endpoint is safe.

Only SCHEDULED, not-yet-started events may be edited. A new start must be in the
future, and the end must be after the start. Reducing capacity below the number
of GOING registrations returns 409. Setting capacity exactly to that count is
allowed. No-op edits preserve updated_at and create no notifications; timestamps
representing the same instant are treated as equal.

Covers must belong to the organizer. Unknown or foreign images return 404.
Replacement/removal uses existing bind/release and storage locking. A cover
referenced by any other valid resource is retained. The existing collector
reclaims unreferenced images after its configured retention, not immediately.

## Cancellation and history

POST cancel accepts an optional body: `{"reason":"Weather"}`; reason may be null
or up to 500 characters. It retains the event and cover, sets status CANCELLED,
records cancelled_at and reason, and moves all GOING registrations to CANCELLED.
Previously withdrawn/removed registrations retain their history. Active count
becomes zero, registration closes, and the event remains readable.

Cancellation is allowed before the start. Repeating cancellation returns the
existing result without changing its original reason/timestamp or duplicating
notifications. There is no physical delete or reopening endpoint in this batch.

## Roster and removal

Roster parameters: status=GOING (default), CANCELLED or REMOVED; page>=1;
limit=1..100 (default 20). Sort is registration created_at, then registration ID.
The response contains items, total, page, limit and has_more. Each item contains
user_id, public_id, username, avatar_url, status, created_at and updated_at.
It excludes emails, credentials and session information.

Removing a confirmed attendee sets REMOVED and releases their place. Repeating
the removal is idempotent and sends no extra notification. A user with no GOING
registration returns 404. Removing attendees after the start/cancellation returns
409, except a repeated already-completed removal, which remains a harmless 204.
The organizer may still inspect roster history after start/cancellation.

The existing RSVP policy prevents a REMOVED attendee from rejoining (403).
Their own withdrawal endpoint cannot erase that status. Reinstatement is not
implemented. A voluntarily CANCELLED attendee may rejoin an open event.

## Durable notifications and integration

| Kind | Recipient | resource_id |
|---|---|---|
| event_updated | Current GOING attendees on an actual change | Event ID |
| event_cancelled | GOING attendees immediately before cancellation | Event ID |
| event_removed | The removed attendee | Event ID |

All use the existing notify helper, which excludes self-notifications. Withdrawn
users, removed users and non-participants do not receive subsequent update or
cancellation notices. Event changes and inbox writes commit together. On a
failure both roll back. Existing list, unread-count and read notification routes
work with these kinds.

This increment does not send SMTP emails or WebSocket events. Jinks can add live
delivery after a successful transaction commit. The frontend needs labels for
these kinds and links to the future event detail page; persistence and the raw
notification API already work. No self-notification exception is added for an
organizer who explicitly RSVPs to their own event.

## Concurrency

Management reuses events.lock_event, the same parent row lock used by RSVP and
withdrawal. Every capacity/attendance mutation follows that rule. A cover edit
acquires the shared storage lock before the event row lock to keep lock ordering
consistent with collection and other cover writes.

Independent-transaction tests observe PostgreSQL blocking to prove overlapping
requests, in both lock orders: shrink vs signup, cancel vs signup, remove vs
signup. Duplicate cancellation is also tested. Notification failures are tested
through the real get_db rollback path, not the shared-Session auth fixture.

## Verification

Run `make up && make test`. The new file is tests/test_event_management.py;
existing tests need not be replaced. Tests use disposable database schemas and
temporary media directories via the existing conftest.

Manual smoke test with organizer A and attendees B/C:

1. A creates an event with capacity 2; B and C register.
2. A lists participants: only A can view the roster, and no email is returned.
3. A tries reducing capacity to 1: 409, no update notification.
4. A edits the location: B/C get event_updated; A gets no self-notification.
5. A removes B: B gets event_removed; B cannot rejoin; one place is released.
6. A cancels with a reason: C gets event_cancelled; B gets no new notice.
7. Refresh/new session: event and notices remain. Marking a notice read updates
   the existing unread count. Repeating cancellation/removal creates no duplicates.
