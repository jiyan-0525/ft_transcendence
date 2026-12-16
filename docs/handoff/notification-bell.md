# Notification bell and visible-item reads

This increment follows the comments/blog increment, PR #43, and its comment-count
compatibility patch. It adds no tables or columns.

## Behavior

- A bell sits immediately before the message icon in the authenticated header.
  Notifications and messages have red numeric badges (99+ display cap; accessible
  labels retain the actual count). Zero hides the badge.
- Clicking the bell opens a scrollable notification dropdown. Escape/Close returns
  focus to the bell; outside click and navigation close the dropdown. The full
  notification history remains available through See all notifications.
- Only rendered rows that are at least half visible in the viewport for the short
  batching window are marked read. IntersectionObserver accounts for ancestor
  clipping. A geometry fallback handles browsers without that API.
- Opening the panel does not clear all unread data. Rows below the scroll area,
  unloaded rows and notifications received while the panel is closed stay unread.
  Hidden browser tabs do not acknowledge notifications. Closing cancels queued reads.
- Read acknowledgements batch explicit IDs. Failure preserves the unread state
  and offers Retry. Refresh cannot replace an acknowledged row with a stale unread
  snapshot. The bell refetches count on notification:new, reconnect, focus and a
  bounded visible-tab polling interval. The full Notifications page uses the same
  visible-item behavior and has no Mark read button.
- Blog/event/friend notification labels are human-readable. Links are optional;
  users do not have to navigate to a target to mark a notification as read.
- The existing chat panel is retained for this increment. The right-side drawer
  and per-conversation tabs are the next change, not part of this patch.

## API

- GET /api/notifications retains its array response and accepts optional positive
  int4 `before` with limit=1..100, sorted by descending ID. GET never marks read.
- POST /api/notifications/read accepts `{ "ids": [12, 13] }` (1..100 strict positive
  int4 IDs) and returns `{ "read_ids": [12, 13], "unread_count": 4 }`.
  Authentication and trusted Origin are required. Only requested IDs belonging to
  the current user are acknowledged. Foreign/missing IDs are ignored without
  exposing their existence. Duplicate reads preserve the first read_at timestamp.
- The single-notification POST /api/notifications/{id}/read remains available to
  existing clients; the UI no longer exposes a manual Mark read action.

## Preparing a comments branch whose database is at f12a67b83c90

A development database may have applied the PR #43 shares migration while the
new feature branch was created from master before #43 merged. Missing migration
files are a code/history mismatch; preserve the database and restore the dependency.

1. Commit the existing comments/blog work so the working tree is clean.
2. Fetch origin and merge origin/feat/feed-profile-shares into this feature branch.
   This preserves the dependency's original commits and does not change master.
3. Apply transcendence-comments-feed43.patch.
4. From packages/server, run `../../.venv/bin/python -m alembic merge heads -m
   "merge feed and article comments"`. Commit the generated merge revision with
   the integration work. It joins the shares and comments heads without data changes.
5. Apply this notification patch, run make migrate and make test, then frontend checks.

The missing-revision scenario was exercised on a disposable PostgreSQL database:
start at f12a67b83c90, retain a pre-existing article/share, upgrade through OAuth,
article comments and the merge revision, then verify data and Alembic metadata.

## Checks

- Notification API ownership, duplicate IDs, idempotency, hidden/unselected data,
  validation, Origin and pagination tests.
- UI visible-only reads, hidden tab, cancelled queued reads, retry, live numeric
  badges, history pagination and subscription cleanup tests.
- Existing chat and notification-page tests updated for the agreed behavior.

Validation on the prepared integration baseline:

- Full backend: 284 passed on disposable PostgreSQL 16.
- Notification/legacy-page/chat frontend tests: 15 passed.
- Frontend typecheck, lint and production build: passed.
- Full frontend: 202 passed, 6 existing AppShell/Marketplace failures, matching the
  failures reproduced on untouched master in the preceding comments increment.
- Patch application and missing-revision database recovery checks: passed.

## Integration after PR #43 and #49 (2026-12-16)

PR #48 now integrates the master version of notifications.py with both APIs:
POST /notifications/read acknowledges the supplied owned IDs and returns the
remaining unread count; POST /notifications/read-all retains #49's explicit bulk
operation and 204 response. The bell still calls only the visible-ID endpoint.
Keep ConfigDict and Field imports: the visible-ID request schema needs both.

Use master as the PR target now that #43 has merged. Do not merge the retired
feed-profile-shares branch: its later 8bc42a61d790 revision was not merged into
master and is not needed here. Master's published Feed revision now follows OAuth;
#48's existing d123be60aba7 revision joins Feed with article comments and remains
the sole head. No additional migration or revision rewrites are needed.

When testing on macOS, invoke pytest directly in packages/server so conftest.py
creates its disposable schema, avoiding the Makefile's reused test-database
migration step. Two integration tests additionally cover visible-read/read-all
coexistence, recipient isolation, timestamp preservation, and trusted-Origin
checks.
