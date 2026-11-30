# Week 2 contracts (draft v0.1)

Status: **proposal for review by B and C.** Nothing here is agreed until B and C
have signed off in the PR. Where this draft and `docs/protocol.md` differ, the
decision is listed in §1 and the protocol is updated with the result.

Conventions follow `docs/protocol.md` §2: JSON in snake_case, session cookie auth,
errors as `{ "error": { "code", "message", "requestId" } }`, and cursor pagination
for lists that can grow.

## 1. Decisions needed

| # | Question | Proposal | Who decides |
|---|---|---|---|
| D1 | Profile path: `:username` or `:id` | `:username` (already implemented) | B |
| D2 | Post images: `POST /api/media` or a post-specific route | `POST /api/media` with `purpose=post_image`, then attach by id | B |
| D3 | Likes: `/api/posts/{id}/like` or `/api/content/{id}/reactions/like` | `/api/posts/{id}/like` for Week 2, reactions generalised later | B |
| D4 | Comments and likes owner | B writes the API, A builds the UI | B and C |
| D5 | Send DMs over REST or `chat:send` on the socket | REST send (`POST`), then the server pushes `chat:message`. One write path, simpler to test. Drop `chat:send` for Week 2 | C |
| D6 | Who can read a post's image, comments or likes | Any signed-in user, Week 2 only. Visibility by friendship comes in Week 3 | B |
| D7 | Non-participant opens a conversation | `404 NOT_FOUND` (does not reveal the conversation exists) | C |
| D8 | New error codes for uploads | Add `FILE_TOO_LARGE` (413) and `UNSUPPORTED_MEDIA_TYPE` (415) to the stable list | B |

## 2. Profile (B)

| Method | Path | Body | Response |
|---|---|---|---|
| `PATCH` | `/api/users/me` | `{ "bio": string or null }` (max 500 chars) | 200 `Profile` |
| `PUT` | `/api/users/me/avatar` | multipart, field `file`; JPEG, PNG or WebP, max 2 MB | 200 `Profile` |
| `DELETE` | `/api/users/me/avatar` | none | 200 `Profile`, `avatar_url: null` |
| `GET` | `/api/users/:username/avatar` | none | 200 image bytes with `Content-Type`; 404 if no upload |

`Profile` is the existing shape: `id`, `username`, `bio`, `avatar_url`, `created_at`,
`is_me`. `avatar_url: null` means the default avatar. The frontend draws initials for
that case (`Avatar` component), so no default image file is needed for Week 2.

Errors: `400 INVALID_PAYLOAD`, `413 FILE_TOO_LARGE`, `415 UNSUPPORTED_MEDIA_TYPE`.
Validation runs on the server, including a magic-byte check on the file, not only the
`Content-Type` header.

## 3. Media (B)

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/media` | Multipart upload; `purpose` is `post_image` in Week 2. Returns the media record |
| `GET` | `/api/media/:id` | Serves the file after the access check (D6) |
| `DELETE` | `/api/media/:id` | Owner only, and only if no post still uses it |

Media record: `{ "id", "purpose", "content_type", "size_bytes", "url", "created_at" }`.
`url` points to `/api/media/:id`; a URL alone never grants access (protocol §12).

Storage: random keys on disk, never the original filename (R5 in PLAN §9).

## 4. Posts with images (B)

Extends the existing post routes. Existing fields stay the same.

- `POST /api/posts` accepts `{ "body": string, "media_ids": [int] }`. `media_ids` is
  optional. Week 2 allows at most one image per post. Each media item must belong to
  the caller and have `purpose: post_image`.
- `PostResponse` gains `media: [{ id, url, content_type }]`, `like_count` and
  `liked_by_me`.
- `GET /api/posts` keeps its cursor and limit and returns the new fields.

Errors: `400` for too many media items or a media item the caller does not own.

## 5. Comments and likes (B)

| Method | Path | Body | Response |
|---|---|---|---|
| `GET` | `/api/posts/:id/comments?limit&before` | none | 200 `{ "items": [Comment], "next_cursor" }`, oldest first |
| `POST` | `/api/posts/:id/comments` | `{ "body": string }` (1–500 chars) | 201 `Comment` |
| `DELETE` | `/api/comments/:id` | none | 204; author, or Moderator/Admin |
| `PUT` | `/api/posts/:id/like` | none | 200 `{ "post_id", "liked": true, "like_count" }` |
| `DELETE` | `/api/posts/:id/like` | none | 200 `{ "post_id", "liked": false, "like_count" }` |

`Comment`: `{ "id", "post_id", "author_id", "author_username", "body", "created_at" }`.

Likes are idempotent: `PUT` twice returns 200 both times and counts one like.

Notifications: a comment or like on someone else's post creates a notification for the
author (C owns the notification itself; see §7).

## 6. Direct messages (B for data, C for delivery)

REST owned by B; the socket push is owned by C.

| Method | Path | Body | Response |
|---|---|---|---|
| `GET` | `/api/conversations` | none | 200 `[ { "id", "participant", "last_message", "unread_count" } ]` |
| `POST` | `/api/conversations` | `{ "user_id": int }` | 201 new, or 200 existing (one conversation per pair) |
| `GET` | `/api/conversations/:id/messages?limit&before` | none | 200 `{ "items": [Message], "next_cursor" }`, newest first |
| `POST` | `/api/conversations/:id/messages` | `{ "body": string, "client_id": string }` (1–2,000 chars) | 201 `Message` |
| `POST` | `/api/conversations/:id/read` | `{ "message_id": int }` | 204; advances the read cursor |

`Message`: `{ "id", "conversation_id", "sender_id", "body", "created_at", "client_id" }`.
`client_id` lets the frontend match its optimistic message with the saved one.

Order of operations for a send: save the message in the database, then push
`chat:message` to the other participant's sockets (protocol §14.4). If the push fails,
the message is still saved and appears on reload.

Unread count = messages after the read cursor, sent by the other participant.

## 7. Notifications and the socket (C)

### Notifications

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/notifications?limit&before` | Newest first, cursor pagination |
| `GET` | `/api/notifications/unread-count` | `{ "count": int }` |
| `POST` | `/api/notifications/:id/read` | 204 |
| `POST` | `/api/notifications/read-all` | 204 |

`Notification`: `{ "id", "type", "actor_id", "actor_username", "target", "read_at", "created_at" }`.

Week 2 types: `friend_request_received`, `friend_request_accepted`, `post_commented`,
`post_liked`. Each is created in the same transaction as the action that causes it.

### Socket (`GET /ws`)

- The handshake needs the session cookie. Without it the server returns `401`.
- Envelope: `{ "type", "payload" }` (protocol §14.2).
- Server → client for Week 2: `chat:message`, `notification:new`, `presence:update`,
  `ws:error`.
- Client → server for Week 2: `presence:subscribe` and `ping`. The heartbeat `ping`
  and its `pong` reply need adding to protocol §14.3, as `module-claims.md` notes.
- Presence: online while the user has at least one open socket. Multiple tabs count
  as one user.
- Reconnect: the client re-subscribes and fetches missed data over REST (protocol §14.5).
  Missed messages and notifications come from the REST list endpoints, not from
  replaying socket frames.

Week 2 target: `/ws` accepts an authenticated connection, pushes a new DM and a new
notification to the other user in real time, and shows online status on profiles.
Multi-tab handling and full reconnect recovery stay in Week 3.

## 8. Frontend consumers (A)

- Profile: uses §2. The edit controls stay hidden on the real API until §2 ships.
- Posts: composer with one optional image (§3, §4); feed shows image, like count and
  comment count (§4, §5).
- Comments and likes: UI on each post (§5).
- Messages: conversation list and thread (§6), using `chat:message` for live updates.
- Notifications: badge from `unread-count` and a list (§7), updated by `notification:new`.

## 9. Ownership summary

| Area | Owner | Reviewer |
|---|---|---|
| Profile, avatar, media, post images | B | C |
| Comments and likes | B | A |
| Direct messages (REST) | B | C |
| Socket, presence, notifications, DM push | C | B |
| Frontend for all of the above | A | the owner of the API |

## 10. Sign-off

- [ ] B agrees with §2, §3, §4, §5 and D1–D4, D6, D8
- [ ] C agrees with §6, §7 and D5, D7
- [ ] A agrees with §8 and the frontend split

Once all three boxes are ticked, B updates `docs/protocol.md` to match and the
contract is final.
