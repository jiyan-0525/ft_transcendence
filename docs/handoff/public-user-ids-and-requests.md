# Stable public user IDs and outgoing request status

Apply after the friends-only feed fix on the current media branch. Stop dev-all,
apply this patch, then run make up, make migrate, make test, make web-test and
make dev-all. Do not clear the database or reapply earlier patches.

## Identifiers

`users.id` stays the internal numeric primary key. Foreign keys, sessions,
friendships, posts and media are unchanged. A new unique, non-null `public_id`
looks like `SN-7A29B4C86D1E035F`: SN prefix plus 16 random uppercase hexadecimal
characters (64 random bits). The value is independent of username/email/role and
is not an authentication credential. Existing authorization checks still apply.

The additive migration backfills all existing users once. New registrations
receive a generated ID; a unique constraint prevents duplicates, with registration
retry on a rare generated-ID collision. Profile editing and registration never
accept a client-chosen public ID. Once assigned, it is stable across reload,
login, avatar and bio edits. Future username changes must also preserve it.
Do not downgrade/reapply the migration merely to change an ID.

Profile GET and auth responses now include `public_id`, alongside the existing
numeric `id`. The profile page shows User ID and a Copy user ID button. Another
signed-in user can read/copy that public identifier on a profile. No email or
other account secrets are returned by profile lookup.

`GET /api/users/by-public-id/{public_id}` provides an authenticated lookup;
outer whitespace/case are normalized. The existing username and numeric-ID
routes remain compatible. The Friends form accepts this public ID (case
insensitive), an exact username, or the legacy numeric ID. New UI examples use
the public ID instead of exposing sequential database numbers.

POST /api/friends/requests accepts **exactly one** of:

```json
{"public_id":"SN-7A29B4C86D1E035F"}
```

or the legacy `{ "user_id": 7 }`. Internal friendship operations continue to use
the resolved numeric ID. Malformed IDs/ambiguous payloads are 422, unknown users
404, self requests 422, existing/reverse friendship conflicts 409. This is additive,
so older consumers can continue to use numeric IDs during integration.

## Request lifecycle

Incoming lists still include only actionable PENDING requests. Outgoing lists
now include the latest PENDING/REJECTED/ACCEPTED row for every recipient; the
frontend renders Pending, Rejected or Accepted explicitly. Refusing a request
therefore no longer makes it disappear for the sender. A rejected row offers
Send again. The existing request row changes back to PENDING, keeping one row per
directional user pair. This is a latest-status view, **not an immutable log of
every attempt**. Previously stored accepted/rejected rows become visible too.

An accepted request is historical proof of that acceptance, not proof the users
are still friends. Current relationships live in the separate Friends list;
removing a friendship updates that list and revokes friends-only post access,
without rewriting the old request to Rejected.

No "you were removed by X" notification is introduced. There is no new real-time
notification channel here; the other browser must refresh. A dedicated removal
notification is a separate product decision and should not be inferred from
request rejection or from the history list.

## Two-account acceptance

1. Sign in as A. Open Profile, see and copy the new User ID. Reload: it is stable.
2. In an independent browser as B, paste A's ID into Add a friend; Send request.
3. Refresh Friends as A: the incoming request appears. Reject it.
4. Refresh Friends as B: the outgoing row remains, marked Rejected.
5. Click Send again as B; refresh A, then Accept. B refreshes and sees Accepted.
6. Both Friends lists include the public ID. Remove the friendship and refresh
   both: it disappears from the current Friends list and from friends-only feeds.
   The latest request still says Accepted; no removal notification is sent.
7. Refresh/login again: the public ID is unchanged and old posts/avatars remain.

Automated coverage includes unique/stable identifiers, authenticated lookup,
client attempts to change IDs, addition by public ID, unknown/malformed/self
IDs, rejected/accepted persistence, retry, privacy of another user's request
list, numeric API compatibility, and frontend display/copy/send/retry.

Validated on an existing PostgreSQL 17 database: additive migration and Alembic
schema check passed. Python 3.14: 49 backend tests passed. Node 22: 136 frontend
tests passed. Typecheck, lint and production build passed. Existing upstream
Starlette/httpx and environment warnings remain; browser two-account acceptance
is provided above and was not executed in this environment.

## Profile lookup compatibility after the master merge

- `GET /api/users/{username}` resolves an exact, case-sensitive username.
- `/api/users/by-username/{username}` remains an explicit equivalent.
- `/api/users/by-public-id/{public_id}` resolves the stable `SN-…` identifier.
- `/api/users/by-id/{user_id}` explicitly resolves an internal numeric ID.
- The legacy `/api/users/{numeric_id}` still falls back to an internal ID when
  no exact username exists. If a username is entirely numeric, that username
  takes priority; use `by-id` for an unambiguous internal-ID lookup.

All reads require a session, return 404 for missing/inactive accounts, and use
the same public profile schema, including `public_id`. Email, role and password
hash stay private. The frontend keeps using the explicit username route.
