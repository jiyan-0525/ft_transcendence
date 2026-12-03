# Chat handoff

The [protocol](../protocol.md#10-chat) is the contract for conversations and messages. Routes live in `packages/server/app/chat.py` and the tests in `packages/server/tests/test_chat.py`.

- Responses use snake_case (`other_user_id`, `unread_count`, `sender_id`, `created_at`). Map them in `lib/mappers.ts` as usual.
- "Message" buttons on the friends and profile pages can call `POST /api/conversations` with `{ "user_id": id }`. It returns the existing conversation if there is one, so the button never needs to check first.
- `GET /api/conversations` gives the inbox with `other_username` and `unread_count`. The order is not fixed yet, so sort on the client if needed.
- Messages come newest first. Reverse them for display. To load older ones, pass the oldest `id` you have as `?before=`. An empty array means the start of the history.
- Call `POST /api/conversations/{id}/read` when a conversation is opened and when a new message arrives while it is open.
- A `403` on send means the two users are no longer friends. Keep showing the history, disable the input and show the server message.
- A `404` means the conversation does not exist or the user is not a member. Treat both the same.

There is no live delivery yet. New messages appear after a reload or a refetch. Live messages and "is typing" come with the WebSocket module.

## Verify locally

1. Run `make up`, `make migrate` and `make test`, then `make dev` and `make web-dev`.
2. Register two users and make them friends.
3. As A, start a conversation with B and send two messages. As B, check that `GET /api/conversations` shows `unread_count: 2`.
4. As B, call `read` and check that the count is 0. Remove the friendship and check that sending returns `403` while the history still loads.
