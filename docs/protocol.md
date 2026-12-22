# Client–Server Protocol (Draft v0.2)

**Status:** health, database readiness, session authentication, the text-post API, friendships, the chat REST API and the marketplace listings API reflect the implementation. Other domain endpoints and the WebSocket contract are proposals.

**Stack:** React 19 + TypeScript frontend (React Router 7, Zustand 5, TanStack
Query 5); Python 3.12 + FastAPI backend; PostgreSQL with SQLAlchemy 2.0 and
Alembic; native JSON WebSocket.

---

## 1. Scope

- REST for ordinary reads and writes: accounts, profiles, friends, communities,
  content, events, marketplace, search, uploads and administration.
- One authenticated WebSocket for chat, notifications and presence.
- PostgreSQL is the authoritative store. A WebSocket frame is never the only
  record of a message or notification.

---

## 2. Conventions

### 2.1 Content type

All requests and responses are UTF-8 JSON unless they are file uploads or file
downloads.

### 2.2 Authentication

Protected REST routes validate the HttpOnly `session` cookie issued at login. The default server-side lifetime is 24 hours and can be changed with `AUTH_SESSION_HOURS`. The cookie uses `SameSite=Lax` and is Secure in production mode. The WebSocket handshake is planned.

Clients never send a user ID to identify themselves for authorisation. The server
derives identity from the session.

### 2.3 Errors

The error envelope is:

```json
{
  "error": {
    "code": "FORBIDDEN",
    "message": "You are not a member of this community.",
    "requestId": "req_01J..."
  }
}
```

Stable codes: `INVALID_PAYLOAD`, `UNAUTHENTICATED`, `FORBIDDEN`, `NOT_FOUND`,
`CONFLICT`, `RATE_LIMITED`, `INTERNAL`.

FastAPI and validation errors use the same envelope. The response header `X-Request-ID` matches `error.requestId`. The React client exposes errors as `ApiError`.

### 2.4 Pagination

Planned cursor pagination for the unified feed, messages and notifications:

```json
{
  "items": [],
  "nextCursor": "eyJpZCI6IjEyMyJ9",
  "hasMore": true
}
```

Limit is capped server-side (default 20, maximum 100). Invalid cursors return
`INVALID_PAYLOAD`.

### 2.5 Validation

Every payload is validated on the server: required fields, lengths, enum values,
IDs, file type and file size. Client validation is for usability only.

---

## 3. Health

### `GET /api/health`

**Response:** `200 application/json`

```json
{ "status": "ok", "service": "community-api" }
```

This is a liveness check. `GET /api/status` checks PostgreSQL and returns `200` with `{"status":"ok","database":"ok"}` or `503` if the database is unavailable.

---

## 4. Authentication

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/auth/register` | Create an account (email, username, password) |
| `POST` | `/api/auth/login` | Email/password login; sets the session cookie |
| `POST` | `/api/auth/logout` | Revoke the current session |
| `GET` | `/api/auth/me` | Current user profile and role |
| `GET` | `/api/auth/oauth/:provider/start` | Begin OAuth 2.0 authorisation (`?mode=login` default; `?mode=link` requires a session) |
| `GET` | `/api/auth/oauth/:provider/callback` | Complete OAuth and create/link the account; always redirects (see below) |
| `GET` | `/api/auth/oauth/:provider/status` | Linked state for the signed-in user: `{provider, linked, login}` |
| `DELETE` | `/api/auth/oauth/:provider` | Unlink a provider (`204`; `409` if it is the only sign-in method) |

Passwords are hashed with Argon2id (`argon2-cffi`, `Type.ID`). Raw passwords are
never logged, stored or returned. The registration contract already implemented in
`packages/server/app/schemas.py` is:

- `email`: valid address, at most 254 characters, normalised to lowercase.
- `username`: 3–50 characters, `^[A-Za-z0-9_]+$`, unique.
- `password`: 8–128 characters, with at least one ASCII uppercase letter, lowercase letter,
  digit and punctuation character. Sent as a secret and stored only as an Argon2id
  hash.

`UserResponse` uses snake_case: `id`, `email`, `username`, `role`, `is_active`,
`created_at`.

Status codes agreed with the frontend (details in `docs/handoff/auth-frontend.md`):

- `register` → `201` with `UserResponse`. Registration does **not** sign the user
  in and sets no cookie. Duplicate email or username → `409 CONFLICT`, with a message naming the conflicting field.
- `login` → `200` with `UserResponse` and the session cookie. Wrong credentials →
  `401 UNAUTHENTICATED`. The login form checks only that the password is present.
- `logout` → `204` and the cookie is cleared.
- `me` → `200` with `UserResponse`, or `401 UNAUTHENTICATED` without a valid session.

### GitHub OAuth (implemented, provider `github` only)

Other `:provider` values return `404`. The flow is browser navigation only:
`start` stores a single-use state (only its SHA-256 hash is kept, 10-minute
expiry, in `oauth_states`), plants the raw state in a short-lived httpOnly
`oauth_state` cookie (`SameSite=Lax`, scoped to `/api/auth/oauth`), and
redirects to GitHub (`read:user user:email` scopes). `callback` first checks
that cookie matches the presented state — a callback from any other browser
is rejected with `invalid_state` and does not burn the state — then burns the
state before any network call, exchanges the code server-side, and redirects
the browser: login success → `PUBLIC_APP_URL/` with a fresh session cookie;
link success → `/settings?oauth=linked`; every failure → `/login?oauth_error=<code>`
(link failures → `/settings?oauth_error=<code>` while the linking session
below is still valid). The state cookie is cleared on every outcome that
passed the browser check. In link mode the callback also re-verifies the
session: it must still be the same user who started linking — after logout
the redirect goes to `/login`, after signing in as a different account to
`/settings`, both with `invalid_state` and no link created.

Error codes: `not_configured` (client id/secret unset), `cancelled`
(`error=access_denied`), `invalid_state` (unknown/expired/replayed state, a
browser-cookie mismatch, or a missing/switched linking session),
`provider_error` (GitHub exchange/lookup failed), `no_verified_email`,
`email_taken_link_required`, `already_linked`, `account_inactive`.

Linking rules (decision D09 — never merge silently by matching email):

- Identity is the provider subject (`github` user id), unique per provider in
  `oauth_accounts`. A returning linked subject signs in directly.
- New subject + primary verified GitHub email with no local user → create the
  account (`email_verified=true`, random unusable password hash,
  `password_login_enabled=false`, username sanitised from the GitHub login).
- New subject whose verified email already belongs to a password account →
  no account, no link, no session (`email_taken_link_required`). The user
  signs in with the password, then links explicitly from Settings
  (`start?mode=link`, which requires that session).
- Subject already linked to a different user during linking → `already_linked`.
- `DELETE` unlink requires a trusted origin and refuses (`409`) when the
  GitHub link is the user's only sign-in method.

Configuration: `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET`, and
`GITHUB_REDIRECT_URI` (defaults to `PUBLIC_APP_URL` + the callback path;
local development must set it to the API origin, e.g.
`http://localhost:8000/api/auth/oauth/github/callback`). See
[`decisions/0007-oauth-github.md`](decisions/0007-oauth-github.md).

---

## 5. Users and friendships

### Implemented friendships

All routes require an active session. The session supplies the acting user. Writes also pass the trusted-origin check. Routes live in `packages/server/app/friends.py`.

A friend request contains `id`, `requester_id`, `requester_username`, `addressee_id`, `addressee_username`, `status` (`PENDING`, `ACCEPTED` or `REJECTED`) and `created_at`. A friend contains `user_id`, `username` and `since`.

| Method | Route | Result |
|---|---|---|
| GET | `/api/friends` | 200 with an array of friends. Empty array if none. |
| GET | `/api/friends/requests` | 200 with `{ "incoming": [...], "outgoing": [...] }`. Only `PENDING` requests, newest first. |
| POST | `/api/friends/requests` | Body `{ "user_id": 7 }`. 201 with the request. See rules below. |
| POST | `/api/friends/requests/{id}/accept` | 200 with the request as `ACCEPTED`. Addressee only. |
| POST | `/api/friends/requests/{id}/reject` | 200 with the request as `REJECTED`. Addressee only. |
| DELETE | `/api/friends/{user_id}` | 204. Either friend may remove the friendship. |

Sending a request:

- To yourself → `422`. Unknown user → `404`.
- Already friends → `409`.
- The other user already has a pending request to you → `409`. Accept theirs instead.
- Sending again while your request is pending returns the same request.
- After a removal or rejection, sending again reopens your earlier request as `PENDING`.

Accept and reject return `404` for an unknown request, `403` when you are not the addressee and `409` when the request is no longer pending. Accepting updates the request and creates the friendship in one transaction. Removing a friendship you do not have returns `404`.

Open decision: whether a rejected requester may ask again (currently allowed).

### Users API

Implemented in `packages/server/app/profiles.py`. All routes require a session.

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/users/:username` | Public profile; exact username first, numeric ID as a legacy fallback |
| `GET` | `/api/users/by-username/:username` | Public profile by username |
| `GET` | `/api/users/by-public-id/:publicId` | Public profile by public user ID |
| `GET` | `/api/users/by-id/:id` | Public profile by internal ID |
| `PATCH` | `/api/users/me` | Update bio |
| `PUT` | `/api/users/me/avatar` | Upload or replace the avatar |
| `DELETE` | `/api/users/me/avatar` | Reset to the default avatar |

Planned:

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/users/:id/content` | Published content by this user |

---

## 6. Communities

Implemented in `packages/server/app/communities.py`. Rules, permission matrix and
error cases are in the [community API contract](handoff/community-api-contract.md).
All routes need a session; writes also pass the trusted-origin check. Communities
are `PUBLIC` only and joining is immediate. Roles are `OWNER` and `MEMBER`. Routes
use the slug.

| Method | Path | Result |
|---|---|---|
| `GET` | `/api/communities` | Page of communities: `q` (name substring; a plain number also matches that exact ID), `scope=all\|joined\|owned`, `sort=newest\|name`, `page`, `limit` |
| `POST` | `/api/communities` | 201; the creator becomes the `OWNER` |
| `GET` | `/api/communities/:slug` | Community with `member_count` and the viewer's `viewer_role` |
| `PATCH` | `/api/communities/:slug` | Owner edits `name` / `description` |
| `DELETE` | `/api/communities/:slug` | Owner archives it (204); data is kept |
| `POST` | `/api/communities/:slug/join` | Join, safe to repeat; a removed user gets 403 |
| `POST` | `/api/communities/:slug/leave` | Leave (204); the owner gets 409 until ownership is transferred |
| `GET` | `/api/communities/:slug/members` | Roster page, members only |
| `DELETE` | `/api/communities/:slug/members/:userId` | Owner removes a member (204) |
| `POST` | `/api/communities/:slug/transfer-ownership` | Owner hands ownership to an active member |
| `GET` | `/api/communities/:slug/posts` | Page of community posts, members only |

Community posts are created with `POST /api/posts` and an optional `community_id`.
They are readable (detail, comments, likes, images) only by active members of a
live community; friendship with the author grants nothing. They are not returned
by `GET /api/posts`, `/api/feed` or profile content.

---

## 7. Content

### Implemented Week 1 text posts

All four routes require an active session. Create and update accept only `{"body":"Hello"}`, with 1–2,000 characters after trimming. Returned posts contain `id`, `author_id`, `author_username`, `body` and `created_at`.

| Method | Route | Result |
|---|---|---|
| GET | `/api/posts` | 200 with a newest-first array. `limit` defaults to 30 and accepts 1–100. |
| POST | `/api/posts` | 201 with the new post. The session supplies the author. |
| PATCH | `/api/posts/{id}` | 200 with the updated post. Author only. |
| DELETE | `/api/posts/{id}` | 204. Author, Moderator or Admin. |

### Planned content API

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/feed` | Chronological feed; filters `all`, `friends`, `communities` |
| `POST` | `/api/articles` | Create an article (title, summary, cover, Markdown, tags) |
| `GET` | `/api/content/:id` | Read one item, subject to visibility |
| `PATCH` | `/api/content/:id` | Author edits |
| `DELETE` | `/api/content/:id` | Author (or platform moderator) deletes |
| `POST` | `/api/content/:id/publish` | Move a draft to published |
| `GET` | `/api/content/:id/comments` | Comment list |
| `POST` | `/api/content/:id/comments` | Add a comment |
| `DELETE` | `/api/comments/:id` | Author or moderator deletes |
| `PUT` | `/api/content/:id/reactions/:kind` | Add a reaction (like, etc.) |
| `DELETE` | `/api/content/:id/reactions/:kind` | Remove a reaction |

Creating content may include `shareToFeed: true`. That choice controls whether the
item appears in the unified feed; edits to a listing do not re-share it.

---

## 8. Events

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/events` | Upcoming events, filters by community and date |
| `POST` | `/api/events` | Create an event |
| `GET` | `/api/events/:id` | Event detail, attendee count and caller's RSVP |
| `PATCH` | `/api/events/:id` | Organiser edits time, place, description or capacity |
| `DELETE` | `/api/events/:id` | Organiser cancels the event |
| `POST` | `/api/events/:id/rsvp` | RSVP `GOING` |
| `DELETE` | `/api/events/:id/rsvp` | Cancel RSVP |
| `GET` | `/api/events/:id/attendees` | Attendee list, subject to privacy |

Status transitions: `UPCOMING → CANCELLED` or `UPCOMING → COMPLETED`. Capacity is
enforced transactionally; the response is `409 CONFLICT` when no seat remains.
Editing the time or place, or cancelling, notifies every attendee.

---

## 9. Marketplace

### Implemented listings API

All routes require an active session (`401` when unauthenticated). Writes also pass the trusted-origin check. Routes live in `packages/server/app/marketplace.py`.

A listing contains `id`, `seller_id`, `seller_username`, `seller_public_id`, `seller_avatar_url`, `title`, `description`, `price_cents`, `currency` (`EUR`, `USD`, `GBP`), `category` (`electronics`, `books`, `furniture`, `clothing`, `sports`, `musical_instruments`, `other`), `condition` (`new`, `like_new`, `good`, `fair`), `location` (nullable), `status` (`AVAILABLE`, `RESERVED`, `SOLD`), `media` (ordered array of `{ id, url, content_type, width, height }`), `is_mine`, `created_at` and `updated_at`.

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/listings` | Browse with `q`, `category`, `condition`, `status`, `seller_username`, `min_price_cents`, `max_price_cents`, `sort` (`newest`, `oldest`, `price_asc`, `price_desc`), `page` and `limit` (1–100). Returns `{ items, total, page, limit, has_more }`. |
| `POST` | `/api/listings` | Create a listing (`201`) with up to 4 owned `media_ids` uploaded via `POST /api/media`. |
| `GET` | `/api/listings/{id}` | Listing detail (`200`, or `404` if missing). |
| `PATCH` | `/api/listings/{id}` | Seller edits fields and/or replaces/reorders `media_ids` (`403` for non-owners). |
| `POST` | `/api/listings/{id}/status` | Seller sets `AVAILABLE`, `RESERVED` or `SOLD` (`403` for non-owners). |
| `DELETE` | `/api/listings/{id}` | Seller, Moderator or Admin deletes the listing (`204`) and releases attached media references. |

### Planned Week 5 integration

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/listings/{id}/contact` | Open a direct conversation with the seller and attach listing context (pending C's non-friend first-contact chat rule D02). |

The first version has no payment, shipping, refund, order or review endpoints.
Images bound to a listing are readable via `GET /api/media/{id}` by any authenticated user and participate in `app.media_lifecycle` reference tracking and advisory locking.

### Query parameters (`GET /api/listings`)

Query parameter names match the URL state used by the Marketplace UI:

| Parameter | Type / Values | Default | Notes |
|---|---|---|---|
| `q` | string (≤120 chars) | — | Case-insensitive substring search on `title`, `description`, `location` (`%`/`_`/`\` escaped) |
| `category` | `electronics`, `books`, `furniture`, `clothing`, `sports`, `musical_instruments`, `other` | — | Exact match |
| `condition` | `new`, `like_new`, `good`, `fair` | — | Exact match |
| `status` | `AVAILABLE`, `RESERVED`, `SOLD` | — | Exact match; omit for all statuses |
| `seller_username` | string (≤50 chars) | — | Filter by seller username (used by "My listings") |
| `min_price_cents` | int (`0..100000000`) | — | Inclusive lower bound |
| `max_price_cents` | int (`0..100000000`) | — | Inclusive upper bound (`min > max` → `422`) |
| `sort` | `newest`, `oldest`, `price_asc`, `price_desc` | `newest` | Deterministic tie-breaking by `created_at`, `id` |
| `page` | int (`>= 1`) | `1` | 1-based page number |
| `limit` | int (`1..100`) | `12` | Page size |

### Request & response examples

#### `GET /api/listings?q=keyboard&category=electronics&condition=like_new&status=AVAILABLE&sort=price_asc&page=1&limit=12`

**Response:** `200 OK`

```json
{
  "items": [
    {
      "id": 14,
      "seller_id": 2,
      "seller_username": "bob",
      "seller_public_id": "USR-BOB0-0002",
      "seller_avatar_url": "/api/media/3",
      "title": "Keychron K2 Mechanical Keyboard",
      "description": "Tactile brown switches with USB-C cable included.",
      "price_cents": 6500,
      "currency": "EUR",
      "category": "electronics",
      "condition": "like_new",
      "location": "Heilbronn Campus",
      "status": "AVAILABLE",
      "media": [
        {
          "id": 21,
          "url": "/api/media/21",
          "content_type": "image/webp",
          "width": 1200,
          "height": 900
        }
      ],
      "is_mine": false,
      "created_at": "2026-12-06T10:15:00Z",
      "updated_at": "2026-12-06T10:15:00Z"
    }
  ],
  "total": 1,
  "page": 1,
  "limit": 12,
  "has_more": false
}
```

#### `POST /api/listings`

**Request:**

```json
{
  "title": "Keychron K2 Mechanical Keyboard",
  "description": "Tactile brown switches with USB-C cable included.",
  "price_cents": 6500,
  "currency": "EUR",
  "category": "electronics",
  "condition": "like_new",
  "location": "Heilbronn Campus",
  "media_ids": [21]
}
```

**Response:** `201 Created`

```json
{
  "id": 14,
  "seller_id": 2,
  "seller_username": "bob",
  "seller_public_id": "USR-BOB0-0002",
  "seller_avatar_url": "/api/media/3",
  "title": "Keychron K2 Mechanical Keyboard",
  "description": "Tactile brown switches with USB-C cable included.",
  "price_cents": 6500,
  "currency": "EUR",
  "category": "electronics",
  "condition": "like_new",
  "location": "Heilbronn Campus",
  "status": "AVAILABLE",
  "media": [
    {
      "id": 21,
      "url": "/api/media/21",
      "content_type": "image/webp",
      "width": 1200,
      "height": 900
    }
  ],
  "is_mine": true,
  "created_at": "2026-12-06T10:15:00Z",
  "updated_at": "2026-12-06T10:15:00Z"
}
```

#### `GET /api/listings/14`

**Response:** `200 OK` — returns the same `ListingResponse` object as `POST /api/listings`, with `is_mine` computed for the authenticated viewer.

#### `PATCH /api/listings/14`

**Request (partial update):**

```json
{
  "price_cents": 5500,
  "location": "Bildungscampus",
  "media_ids": [21, 22]
}
```

**Response:** `200 OK`

```json
{
  "id": 14,
  "seller_id": 2,
  "seller_username": "bob",
  "seller_public_id": "USR-BOB0-0002",
  "seller_avatar_url": "/api/media/3",
  "title": "Keychron K2 Mechanical Keyboard",
  "description": "Tactile brown switches with USB-C cable included.",
  "price_cents": 5500,
  "currency": "EUR",
  "category": "electronics",
  "condition": "like_new",
  "location": "Bildungscampus",
  "status": "AVAILABLE",
  "media": [
    {
      "id": 21,
      "url": "/api/media/21",
      "content_type": "image/webp",
      "width": 1200,
      "height": 900
    },
    {
      "id": 22,
      "url": "/api/media/22",
      "content_type": "image/png",
      "width": 800,
      "height": 600
    }
  ],
  "is_mine": true,
  "created_at": "2026-12-06T10:15:00Z",
  "updated_at": "2026-12-06T11:02:00Z"
}
```

#### `POST /api/listings/14/status`

**Request:**

```json
{
  "status": "SOLD"
}
```

**Response:** `200 OK` — returns the updated `ListingResponse` with `"status": "SOLD"` and refreshed `updated_at`.

#### `DELETE /api/listings/14`

**Response:** `204 No Content` (empty body). Attached media references are released for background retention cleanup if no other resource references them.

#### Error responses

All errors use the shared envelope (`X-Request-ID` matches `error.requestId`):

- **Unauthenticated (`401`):**
  ```json
  { "error": { "code": "UNAUTHENTICATED", "message": "Authentication required.", "requestId": "9f2a..." } }
  ```
- **Forbidden — non-owner edit/status or non-moderator delete (`403`):**
  ```json
  { "error": { "code": "FORBIDDEN", "message": "Only the owner can perform this action.", "requestId": "4b1c..." } }
  ```
- **Not found — missing listing or unowned `media_id` (`404`):**
  ```json
  { "error": { "code": "NOT_FOUND", "message": "Listing not found.", "requestId": "7c3d..." } }
  ```
- **Validation error — invalid enum, `min_price_cents > max_price_cents`, duplicate `media_ids`, or unknown fields (`422`):**
  ```json
  { "error": { "code": "INVALID_PAYLOAD", "message": "Minimum price cannot exceed maximum price.", "requestId": "2e8f..." } }
  ```

---

## 10. Chat

All routes require an active session. The session supplies the acting user and the message sender. Writes also pass the trusted-origin check. Routes live in `packages/server/app/chat.py`.

A conversation is between exactly two users. It contains `id`, `other_user_id`, `other_username`, `created_at` and `unread_count`. A message contains `id`, `conversation_id`, `sender_id`, `body` and `created_at`.

| Method | Route | Result |
|---|---|---|
| GET | `/api/conversations` | 200 with an array of my conversations. Empty array if none. |
| POST | `/api/conversations` | Body `{ "user_id": 7 }`. 201 with the conversation. Returns the existing one if the pair already has one. |
| GET | `/api/conversations/{id}/messages` | 200 with up to 50 messages, newest first. `?before={message_id}` returns the 50 older than that message. `?after={message_id}` returns up to 50 newer ones, **oldest first**, for catching up after a reconnect. |
| POST | `/api/conversations/{id}/messages` | Body `{ "body": "..." }`. 201 with the message. |
| POST | `/api/conversations/{id}/read` | 204. Marks everything up to now as read. |

Rules:

- Only friends may start a conversation or send a message → otherwise `403`. Friendship is checked again on every send.
- After a friendship ends, both members can still read the history but cannot send (`403`).
- Not a member, or the conversation does not exist → `404`. The response does not reveal whether the conversation exists.
- Starting a conversation with yourself → `422`. Unknown user → `404`.
- `body` is trimmed and must be 1–2000 characters → otherwise `422`.
- A `before` or `after` cursor that is unknown or belongs to another conversation → `404`. Both at once → `400`. An empty array means the start of the history (`before`) or that the client is up to date (`after`).
- `unread_count` counts messages from the other member that are newer than my last `read` call. My own messages never count.

New messages, typing and online status arrive over the WebSocket (§14).

---

## 11. Notifications

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/notifications` | Paginated notification centre |
| `GET` | `/api/notifications/unread-count` | Badge count |
| `POST` | `/api/notifications/:id/read` | Mark one read |
| `POST` | `/api/notifications/read-all` | Mark all read |
| `GET` | `/api/notifications/settings` | Per-type preferences |
| `PATCH` | `/api/notifications/settings` | Update preferences |

Triggers: friend request received/accepted, comment or reaction on owned content,
attended event modified/cancelled, and a new event in a followed community.

Community notifications (implemented). `resource_id` is the community ID. There are
no self-notifications and no repeated notices for repeated actions:

| Kind | Recipient | When |
|---|---|---|
| `community_joined` | the owner | someone newly joins or rejoins |
| `community_removed` | the removed member | the owner removes them |
| `community_owner_transferred` | the new owner | ownership is handed to them |
| `community_archived` | every other active member | the owner archives the community |

### Settings

A user can turn off single notification kinds. Every kind is on by default.
While a kind is off, `notify()` creates no notification of that kind for the
user, so no `notification:new` frame is pushed either. Notifications that
already exist are not touched.

`GET /api/notifications/settings` returns `200` with every kind and whether it is on:

```json
{ "friend_requested": true, "friend_accepted": true, "post_commented": true,
  "post_liked": false, "article_commented": true, "event_updated": true,
  "event_cancelled": true, "event_removed": true }
```

`PATCH /api/notifications/settings` takes only the kinds to change, for example
`{ "post_liked": false }`, and returns `200` with the full new state in the same
shape as `GET`. Sending a kind that is already in the requested state is not an error.

| Status | When |
|---|---|
| `401 UNAUTHENTICATED` | No session |
| `403 FORBIDDEN` | Untrusted `Origin` (`PATCH` only) |
| `422 INVALID_PAYLOAD` | Unknown kind or a value that is not a boolean. Nothing is changed, not even the valid kinds in the same request |

**Adding a new kind:** add it to `NOTIFICATION_KINDS` in
`packages/server/app/notifications.py`. Until it is listed there, the kind is
still delivered but users cannot turn it off and `GET` does not return it.

---

## 12. Search and media

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/search` | `q`, `type`, filters, sort, cursor |
| `POST` | `/api/media` | Multipart upload; returns metadata and a signed/authorised URL |
| `GET` | `/api/media/:id` | Download or stream with an access check |
| `DELETE` | `/api/media/:id` | Delete an owned, unreferenced file |

Search applies the same visibility rules as direct reads. Media access is checked
per request; a URL alone is not authorisation.

---

## 13. Administration

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/admin/users` | Search users including email (ADMIN only); q, offset, limit |
| `GET` | `/api/admin/users/{id}` | Account detail (ADMIN only) |
| `PATCH` | `/api/admin/users/{id}` | Edit allowed profile fields, request verified email change, role/status or avatar reset; administrator password required |
| `DELETE` | `/api/admin/users/{id}` | Logical deletion with retained history; administrator password required |
| `POST` | `/api/admin/users/{id}/revoke-sessions` | Revoke sessions and unused account tokens (ADMIN only) |
| `GET` | `/api/admin/audit` | Recent successful administrative actions (ADMIN only) |
| `GET` | `/api/admin/content` | Filtered/paginated moderation content (ADMIN, MODERATOR) |
| `GET` | `/api/admin/content/{kind}/{content_id}/media/{media_id}` | Staff-only preview of an image attached to the specified content |

Content removal reuses the existing post/comment/article/listing DELETE routes.
Moderating an upcoming event uses `POST /api/events/{id}/cancel` with a reason;
it does not grant organizer editing or participant-management powers. There is no
separate `/role` or `/content/:id/hide` endpoint.

Authenticated USER requests receive 403; unauthenticated requests receive 401.
MODERATOR can enter the content panel but cannot fetch user emails or manage
accounts/roles/sessions. Staff roles never grant private-chat access or community
ownership. Admin email edits require confirmation at the new address. See
[administration completion](handoff/admin-completion.md) for request fields,
logical-deletion retention, concurrency rules and the complete permission matrix.

---

## 14. WebSocket (planned)

### 14.1 Connection

**Endpoint:** `GET /ws` (upgrade; `ws://` locally, `wss://` behind HTTPS).

The handshake requires a valid session cookie. The server rejects unauthenticated
upgrades with `401`. One connection per tab is normal; the hub tracks all sockets
for a user and computes presence per user.

### 14.2 Envelope

```json
{ "type": "typing:start", "payload": { "conversationId": 12 } }
```

`type` is required. Unknown types and invalid payloads are rejected with
`ws:error` and never crash the hub.

### 14.3 Client → server

| Type | Payload | Notes |
|---|---|---|
| `ping` | none | **Implemented.** Answered with `pong` |
| `typing:start` / `typing:stop` | `{ conversationId }` | **Implemented.** Ephemeral, not persisted. Forwarded to the other member only if the sender is a member and still a friend |
| `chat:send` | `{ conversationId, body, clientId }` | Not implemented. Send over REST (`POST /api/conversations/{id}/messages`, §10) |
| `chat:read` | `{ conversationId, messageId }` | Not implemented. Use `POST /api/conversations/{id}/read` |
| `presence:subscribe` | `{ userIds }` | Not implemented. Friends' presence is sent automatically (§14.4) |
| `notifications:ack` | `{ notificationId }` | Mark delivered/read according to the endpoint used |

### 14.4 Server → client

| Type | Payload | Notes |
|---|---|---|
| `chat:message` | `{ conversationId, message }` | **Implemented.** Sent to every tab of both members after the message is committed. `message` has the same snake_case shape as the REST response (§10) |
| `typing:start` / `typing:stop` | `{ conversationId, userId }` | **Implemented.** `userId` is the member who is typing |
| `chat:read` | `{ conversationId, userId, messageId }` | Read receipt |
| `notification:new` | `{ id, kind, actorId, resourceId }` | **Implemented.** Sent to every tab of the recipient after the notification is committed. Clients refetch `GET /api/notifications` and the unread count; the web app's Notifications page does this, a global unread badge is not wired yet. |
| `presence:update` | `{ userId, online }` | **Implemented.** Friends only. A user is online while at least one tab is connected; friends get `online: true` on the first tab and `online: false` when the last tab closes. Right after `ws:ready`, a new socket gets one `online: true` frame per friend who is already online |
| `community:member_changed` | `{ communityId, userId, action }` | Planned, **not implemented**. Community changes are delivered as `notification:new` today (kinds in §11) |
| `event:changed` | `{ eventId, action }` | Optional live update |
| `ws:error` | `{ code, message }` | Invalid frame or forbidden action. Codes: `INVALID_PAYLOAD` (bad JSON, missing `type`, `conversationId` not a number), `FORBIDDEN` (not a member or no longer friends), `UNSUPPORTED_EVENT` (type not implemented) |

### 14.5 Reconnect

1. The client reconnects with the same session.
2. For the open conversation it calls `GET /api/conversations/{id}/messages?after={last id}`
   and repeats with the last returned id until the array is empty.
3. It refetches `GET /api/conversations` for the unread counts of all other conversations.
4. It refetches the notification list and unread count.
5. Presence starts empty; the server sends `presence:update` for every friend who is
   online right after `ws:ready`.

Nothing is replayed over the socket. Missed data always comes from REST.

No message is lost because every message and notification is persisted before it
is pushed.

---

## 15. Open decisions

1. Session cookie versus bearer-only for the SPA; both may be supported.
2. ~~Visibility policy for community content~~ Decided for communities: a known
   PUBLIC community answers `403` to non-members for the roster and post list; an
   inaccessible post, comment or image answers `404`. See the
   [community API contract](handoff/community-api-contract.md).
3. Whether live read receipts (`chat:read`) are in scope. Typing indicators are
   implemented (§14).
4. Signed media URLs versus authenticated streaming for large files.
5. API versioning (`/api/v1`) before the first public demo.

## Implemented shared image storage

`POST /api/media` accepts multipart `file`; `GET /api/media/{id}` serves owner-only
image bytes. Both require a session. See [media handoff](handoff/media-frontend.md)
for formats, limits, errors and the boundary for future avatar/post bindings.
The general media/search table above remains the planned full domain API.

## Implemented Profile/WebSocket increment

Authenticated Profile reads, own-avatar bind/reset, checked avatar media reads,
and `/ws` session/origin validation with ping/pong are implemented. Domain chat
and notifications frames above remain planned. See [current guide](handoff/websocket-foundation.md).

## Week 2 media-branch integration candidate (2026-12-03)

The integration branch reuses PR #29 comments/likes and PR #31 chat REST while
retaining shared `/api/media` bindings and friends-only post visibility. The
notification inbox and cross-module acceptance steps are described in
[`handoff/week-2-integration.md`](handoff/week-2-integration.md).
This candidate does not change the realtime event contract; chat and notifications
currently require refresh until Jinks integrates live delivery.

## Account security and administration candidate (2026-12-05)

New registrations require email verification. Login accepts `remember_me`;
password/email changes, verification/reset links and Admin-only user/role/session
management are documented in [the account handoff](handoff/account-security-admin.md).
Existing accounts retain access through the migration. Community roles and account
retention/anonymisation are separate work; no private-message staff override exists.

## Live chat delivery (2026-12-08)

`chat:message`, `notification:new`, `presence:update` and typing forwarding are implemented on the `/ws` hub (§14.3, §14.4).
Messages are still sent over REST; the server pushes them after the commit, so
nothing is lost if a socket is down. Clients fetch missed messages over REST after
a reconnect. See [the chat handoff](handoff/chat-frontend.md).

## Notification bell and visible reads

`GET /api/notifications` also accepts `before=<positive int4 id>` for descending-ID
history pagination; `limit` remains 1..100. Fetching notifications never marks them read.

`POST /api/notifications/read` accepts `{"ids":[12,13]}` (1..100 strict positive int4
IDs), requires the current session and trusted Origin, and acknowledges only the
requested notifications belonging to that user. It returns
`{"read_ids":[12,13],"unread_count":4}`. Foreign/missing IDs are ignored; repeated
acknowledgements preserve the original read_at. No mark-all behavior is implied.

The bell dropdown and Notifications page automatically acknowledge only visible
rows in a foreground browser tab. Unloaded/offscreen notifications remain unread.
The existing single-ID read endpoint is retained for compatibility. See
[notification bell handoff](handoff/notification-bell.md).
