# Week 2 integration and acceptance

UI update: 2026-12-05 — see [chat-entry-profile.md](chat-entry-profile.md) for the current entry points and polling behavior. The remaining sections retain the original integration snapshot.

Snapshot: 2026-12-03. Base: the browser-tested `feat/media-storage` patch series,
including public user IDs and outgoing request status. This is an integration
candidate on a separate branch; it does not merge or modify teammates' PRs.

## Reuse and ownership

| Source | Reused here | Remaining coordination |
| --- | --- | --- |
| PR #29, `67c1ec4b5acec65aeee3cc87406fd6da824ac031` | Comment model/API/component, post-like semantics, original interaction migration revisions | Shared media remains `/api/media` + JSON `media_ids`; do not introduce a second photo/avatar store. Resolve overlapping Profile/Feed files before merging the branches. |
| PR #31, `5345982c63e96973548fbb22fbb5e0f57587818d` | Chat models, `app/chat.py`, original chat migration and chat tests | Jinks owns realtime message delivery/typing. The REST implementation is unchanged. |
| Browser-tested media branch | Profile view/edit, header avatar, stable public IDs, request status, shared storage, friends-only feed/image reads | Keep these tested behaviors during integration. |
| This integration | Permission checks for comments/likes, inbox persistence/read/count, friend/interaction notification transactions, REST chat UI, acceptance tests | Real browser acceptance and realtime delivery remain outstanding. |

PR links: <https://github.com/jiyan-0525/ft_transcendence/pull/29>
and <https://github.com/jiyan-0525/ft_transcendence/pull/31>.
Nothing has been posted as a review/comment or merged on GitHub.

## API decisions in this branch

- Upload through `POST /api/media`; bind using `POST /api/posts` with
  `{ "body": "caption", "media_ids": [123] }`. Existing avatar JSON binding stays.
- `PUT`/`DELETE /api/posts/{id}/like` returns the full post, including
  `like_count` and `liked_by_me`. Repeated PUT is idempotent.
- `GET`/`POST /api/posts/{id}/comments` requires access to the parent post;
  strangers and former friends receive 404. `DELETE /api/comments/{id}` keeps
  #29's author/Moderator/Admin policy.
- `GET /api/notifications` returns the latest 50 items, up to 100 with `limit`.
  Each item has `id`, `actor_username`, `kind`, `resource_id`, `read_at`, `created_at`.
  `GET /api/notifications/unread-count` counts **all** unread items for the caller.
  `POST /api/notifications/{id}/read` is idempotent, recipient-only, 204 or 404.
- Kinds currently emitted: `friend_requested`, `friend_accepted`, `post_commented`,
  `post_liked`. Notifications are inserted in the domain transaction, never for
  self-interactions. Duplicate pending requests/duplicate likes do not notify twice.
- Rejection stays in outgoing request history. Removing a friend does not send
  an explicit unfriend notification. No DM notification writer was added to
  Jinks' chat routes; conversation unread counts already come from his API.
- `/messages` and `/messages/:conversationId` use #31's five REST endpoints.
  Start a conversation by selecting a friend; newest history is shown in chronological
  order, with a Load older messages button. Open/read clears conversation unread count.
  After unfriend, history remains readable but sending returns 403.
- `/notifications` and Messages have explicit refresh buttons. No live arrival,
  automatic badge updates, typing indicators or online presence are claimed.

## Migration compatibility

Original revisions `82fceb7997de`, `1f697effad56`, `261229332feb`, `ba301ac8e475`
and `0018c3a50d0a` are retained. The final revision `a612d7e8f901` joins the media,
interaction and chat heads and creates only `notifications`.

Both profile branches add `users.bio`. Their upgrade routines now check whether
that one shared column already exists. Their downgrades retain it while the other
branch's marker columns still exist. No migration version is stamped and no
existing file/data is deleted. This compatibility edit must be retained when
resolving future migration-file conflicts.

Legacy `avatar_path`, `avatar_updated_at` and `image_path` columns are retained for
schema compatibility. This branch's UI uses shared media bindings. If real uploads
already exist under PR #29's path-based implementation, they need a separate data/file
conversion before replacing that deployment; this patch does not migrate those files.

Do not re-create comments/chat tables with new revision numbers, and do not apply
this patch to a branch already carrying #29/#31 application changes. It targets the
tested media branch, and `git apply --check` must succeed first.

## Verify on the Mac

First commit and push the version already tested in the browser. Keep this work on
a separate integration branch; do not merge other PRs into it before applying this patch.

```bash
git switch feat/media-storage
git add -A
git commit -m "feat: deliver profiles, shared media and friends workflow"
git push -u origin feat/media-storage

git switch -c feat/week2-integration
git apply --check ~/Downloads/transcendence-week2-integration.patch &&
git apply ~/Downloads/transcendence-week2-integration.patch
make up && make migrate && make test && make web-test
make dev-all
```

If the first commit reports nothing to commit, continue with the push. Review staged
changes before committing if unrelated local edits exist. Do not reset the database.

Use two independent browser profiles, A and B, and optionally a third stranger C.
Run in real API mode (`VITE_USE_MOCKS=false`).

| Step | Action | Expected result |
| --- | --- | --- |
| 1 | Open Profile, edit bio/avatar, save, return and reload | Profile is a read view; header and Profile show the same persisted avatar; public ID is visible/copyable. |
| 2 | A creates an image post before becoming friends | A sees it; B's feed excludes it and fetching its image URL as B returns 404. |
| 3 | A requests B using B's public ID; repeat request | B has one pending request and one request notification. |
| 4 | B rejects | A's outgoing request shows Rejected; B has no pending request. |
| 5 | A sends again; B accepts | Both friend lists update; A receives an acceptance notification; B can now read A's post and image. |
| 6 | B opens Comments, adds a comment, likes twice and unlikes | Comment survives refresh; duplicate PUT counts once; unlike returns count to zero. A sees comment/like notifications. |
| 7 | A opens Notifications, marks one read, reloads | Item remains Read; count drops once, including if mark-read is repeated. C cannot list or mark another user's notification. |
| 8 | In Friends or a friend Profile, click Chat; send in both directions | Chat opens in the header panel. The other user sees a red dot within about 5 seconds; clicking the icon opens the inbox. Opening a conversation clears its unread count. C receives 404 for guessed conversation URLs. |
| 9 | Remove friend, refresh both feeds | Other user's post/image/comments/likes are inaccessible. Chat history remains; send fails 403. No explicit unfriend notification. |
| 10 | Logout, open authenticated URLs | Protected APIs return 401; no prior user's notification/chat state remains visible. |

## Automated verification record

- PostgreSQL existing media installation: upgraded from `f30a68c2d971` and
  `alembic check` reports no schema drift.
- Separate clean PostgreSQL database: upgraded through master's `82fceb7997de`
  first, then to the integration head; `alembic check` passes.
- Backend suite: 76 tests passed.
- Frontend suite: 138 tests; typecheck, lint and production build pass.
- Cross-module test covers private images, friendship, interaction permissions,
  idempotent like/read, inbox isolation, chat unread/history, and unfriend revocation.
- Real-browser automation could not launch because the environment's Chromium
  executable is missing and downloading a browser failed. It is not marked passed.

## Realtime handoff for Jinks

The existing `app/realtime.py` transport owns Session/Origin checks, bounded
per-user queues and disconnect cleanup. Domain code must authorize recipients and
commit first, then call `await hub.send_user(user_id, event_type, payload)` from an async context.
Do not call it synchronously from the current `def` REST handlers.

Before agreeing event names/payloads, keep REST as source of truth: reconnect should
fetch conversations/messages/inbox again. Candidate event names are not a signed-off
contract. No chat/socket handler or live notification event was implemented here.
Jinks can attach live delivery and typing without replacing these REST screens.

Week 2 is not fully accepted until two real browsers receive live chat/notifications
without refresh and Session/Origin, logout, reconnect and unauthorized access are
verified against the final merged version.
