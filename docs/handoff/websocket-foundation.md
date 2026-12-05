# WebSocket foundation and Profile avatar delivery

Apply this increment **after** `transcendence-media-storage.patch`. No chat branch
merge is required. The new avatar migration descends from the media migration.

## Verify Profile in the browser

Run `make setup`, `make up`, `make migrate`, `make web-install`, `make test`,
`make web-test`, then `make dev-all`. Open **http://localhost:5173** and sign in.
Use the account menu's Profile link (or `/profile/YOUR_USERNAME`). Select a JPEG,
PNG or WebP and click **Upload avatar**. The image is uploaded, bound to the
current user and shown on this page. Reload: it remains. Use **Use default avatar**
to remove the binding and restore initials. This does not delete the stored file.

A second signed-in account can open that same Profile URL and see the avatar;
it cannot edit it. Unattached images remain private. Replacing/resetting the
avatar makes the old image private again. No anonymous profiles are exposed yet.
The navbar avatar, profile biography/editing, user posts and post attachments
are outside this minimal validation page and remain follow-up work for D/Jiyan.

REST:
- `GET /api/users/by-username/{username}` or `/api/users/{user_id}`: id, username,
  avatar_url. Login required; email/account internals are never returned.
- `PUT /api/users/me/avatar` with `{ "media_id": 17 }`: bind only your own upload.
- `DELETE /api/users/me/avatar`: return updated profile with null avatar_url.
- `/api/media/{id}` now additionally permits authenticated reads of an image
  currently referenced as an avatar. Post reads still need post-visibility checks.

## Verify the WebSocket

The app automatically connects after real API login/session restore, not in mock
mode. Browser developer tools → Network → WS → `/ws` should show **101** and:

```json
{"type":"ws:ready","payload":{"userId":7}}
```

The existing client sends `{"type":"ping"}` every 30 seconds; the server answers
`{"type":"pong"}`. For a manual check in the same signed-in page console:

```js
const socket = new WebSocket(`${location.protocol === 'https:' ? 'wss:' : 'ws:'}//${location.host}/ws`)
socket.onmessage = event => console.log(JSON.parse(event.data))
socket.onopen = () => socket.send(JSON.stringify({type: 'ping'}))
// Finish this manual check with socket.close().
```

Do not paste session tokens anywhere. The browser sends its HttpOnly cookie.
Swagger does not execute WebSocket handshakes: use the actual app browser page.
A socket is deliberately rejected if Origin is absent/untrusted or its session
is missing, revoked, expired, or belongs to a disabled user.

Close codes after an accepted connection: 4401 invalid session, 1001 idle timeout,
1003 binary frame, 1009 oversized text, 1013 slow consumer. Before accept, an
ASGI server normally rejects with HTTP 403 (the attempted 4401/4403 close code is
visible in in-process tests, not necessarily in the browser). Session checks run
on each inbound frame and before outbound domain pushes, plus every 5 seconds
when idle. Logout in one tab therefore closes other sockets for that same session
within the interval. Independent sessions for that account remain active.

Development permits exact localhost/127.0.0.1 origins on 5173/8000. Production
uses only AUTH_ALLOWED_ORIGIN (already set by the HTTPS Compose stack). Defaults:
WS_SESSION_CHECK_SECONDS=5, WS_IDLE_SECONDS=90, WS_MAX_MESSAGE_BYTES=16384. The
periodic DB queries open and close their own short transactions.

## Jinks integration

`app.realtime.hub` tracks multiple sockets per user. `hub.connection_count(user_id)`
counts connected tabs; it is an internal primitive, not a public presence API.
`await hub.send_user(user_id, event_type, payload)` sends only to that recipient's
valid sessions. Do not broadcast private data to all connected users.

For a synchronous FastAPI route, after authorizing the conversation and committing
the message, schedule the async hub call using FastAPI BackgroundTasks:

```python
background_tasks.add_task(
    hub.send_user, recipient_id, "chat:message", serialized_message
)
```

For an async handler, await `hub.send_user(...)` after persistence. Select recipients
server-side. The transport does not accept client-provided subscriptions or routes;
only `ping` is handled inbound, and all other events produce `ws:error`.
Chat send/history/unread, notifications persistence and presence policy still
belong to their domain implementations. Persist first and recover missing events
through REST; the hub is not a durable queue.

This foundation supports **one API worker/process** (current Uvicorn command).
Multiple replicas/workers need a shared broker. Each connection has a bounded
outbound queue and a send timeout. Multi-tab disconnect removes only that socket.
The client no longer registers every browser handler twice and stops retrying
accepted sockets closed with 4401/4403; regular network drops still reconnect.

## Validation recorded for this patch

PostgreSQL 17: clean migration chain and schema check passed; full backend suite
43 passed (one existing upstream Starlette/httpx deprecation warning). Frontend
Node 22: 122 tests passed; lint, typecheck and production build passed. Real
Uvicorn TCP WebSocket handshake and ping/pong passed. Docker/browser visual
verification remains a local acceptance step; no Docker runtime was available.
