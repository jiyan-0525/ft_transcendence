# Chat handoff

The [protocol](../protocol.md#10-chat) is the contract for conversations and messages. Routes live in `packages/server/app/chat.py` and the tests in `packages/server/tests/test_chat.py`.

- Responses use snake_case (`other_user_id`, `unread_count`, `sender_id`, `created_at`). Map them in `lib/mappers.ts` as usual.
- "Message" buttons on the friends and profile pages can call `POST /api/conversations` with `{ "user_id": id }`. It returns the existing conversation if there is one, so the button never needs to check first.
- `GET /api/conversations` gives the inbox with `other_username` and `unread_count`. The order is not fixed yet, so sort on the client if needed.
- Messages come newest first. Reverse them for display. To load older ones, pass the oldest `id` you have as `?before=`. An empty array means the start of the history.
- Call `POST /api/conversations/{id}/read` when a conversation is opened and when a new message arrives while it is open.
- A `403` on send means the two users are no longer friends. Keep showing the history, disable the input and show the server message.
- A `404` means the conversation does not exist or the user is not a member. Treat both the same.

## Live updates over `/ws`

The WebSocket contract is in [protocol §14](../protocol.md#14-websocket-planned).

- Keep sending messages with REST. After the commit the server pushes `chat:message` with `{ conversationId, message }` to every open tab of **both** members. `message` has the same shape as the REST response, so the same mapper works.
- The sender gets the event too. Deduplicate by `message.id`, because the REST response and the push can both arrive.
- If the conversation is open, append the message and call `read`. If not, increase its `unread_count` in the inbox.
- For "is typing", send `{ "type": "typing:start", "payload": { "conversationId": 12 } }` when the user starts typing and `typing:stop` when they stop or send. The other member receives `{ conversationId, userId }`. Hide the indicator after a few seconds without a new `typing:start`, because a `typing:stop` can get lost.
- A `ws:error` with code `FORBIDDEN` means the users are no longer friends; disable the input as with a `403`.
- After a reconnect, call `GET /api/conversations/{id}/messages?after={last id you have}` for the open conversation. It returns newer messages **oldest first**; repeat with the last id until the array is empty. Then refetch the inbox for unread counts. Nothing is pushed for the time the socket was down.
- Online status: `presence:update` `{ userId, online }` arrives for friends only. Keep a set of online user ids, starting empty on every (re)connect; the server sends one `online: true` per friend who is already online right after `ws:ready`. Show it with `<Avatar status="online" | "offline">`. Treat everyone as offline while the socket is disconnected.

## Verify locally

1. Run `make up`, `make migrate` and `make test`, then `make dev` and `make web-dev`.
2. Register two users and make them friends.
3. As A, start a conversation with B and send two messages. As B, check that `GET /api/conversations` shows `unread_count: 2`.
4. As B, call `read` and check that the count is 0.
5. Open the app as A and B in two browsers. Send a message as A and check that it appears for B without a reload. Type as B and check that A sees the indicator.
6. Remove the friendship and check that sending returns `403` while the history still loads.
