# Profile, avatars, image posts and Friends acceptance

## Apply to the local media branch

This increment is based on the media storage + Profile/WebSocket patch + test-fix
+ profile-navigation-fix sequence. Do not reapply those patches. Stop dev-all with
Ctrl-C, apply this patch, then run:

```bash
make up
make migrate
make test
make web-test
make web-typecheck
make dev-all
```

Migration e29d651a4b70 adds nullable users.bio and posts.media_id; existing users,
posts, files and avatar bindings are retained. The migration descends from
`d7a0e3f19b82`. Before merging latest master, reconcile its separate profile-fields
migration and the media branch heads; do not blindly apply two bio-column
migrations or overwrite the team's newer Profile UI. This patch targets the
user's current local media branch, not PR #27's proposed final contract.

## Profile GET and editing

`GET /api/users/by-username/{username}` (also the existing numeric-ID read route)
returns exactly id, username, avatar_url, bio, created_at, is_me. It requires a
session and never exposes email/password/session information.

- `/profile/{username}` is a GET-only display: avatar, username, member-since date,
  bio, and an Edit profile link shown only for the current user.
- `/profile/{username}/edit` is the separate editing page.
- `PATCH /api/users/me` updates only bio (nullable, up to 500 characters).
- Avatar uses the existing upload-then-bind contract: POST /api/media, followed
  by PUT /api/users/me/avatar with {media_id}; DELETE resets to initials.
- PUT/DELETE returns the complete Profile response. Auth register/login/me also
  return avatar_url so the header survives reload/login. Existing auth fields
  remain unchanged.
- Profile editing updates the account store immediately, so the header avatar
  changes without re-login. No hardcoded online indicator is shown.

Check: sign in as A → Profile (no upload controls) → Edit profile → update bio →
upload avatar → header changes → Back to profile → reload → avatar/bio persist →
reset avatar in editing → initials return in header and profile. As B, view A's
profile: data is visible, Edit profile is absent. Directly opening A's editing
URL as B never offers mutation controls; server writes always target the session
user and reject binding another user's uploaded image.

## Image posts

POST /api/posts accepts {body, media_ids:[id]}, at most one optional image. Text
may be empty only when an image is attached. Existing text-only requests work.
Response adds media:[{id,url,content_type}] and author_avatar_url. PATCH preserves
the attached image when media_ids is omitted; [] removes it. Binding another
user's image returns 404; more than one image returns 422. Posts are visible only to their author and confirmed friends. Pending/rejected
requests do not grant access. The same predicate guards attached post images.

The feed provides an optional image picker and Remove image control. Post first
uploads bytes, then binds the returned ID. An image-only post is supported.
Feed images use the authorized media URL; author names link to profiles.

Check with two independent sessions A/B:
1. A posts text plus one JPEG/PNG/WebP; feed renders the image.
2. Before friendship, B cannot see A's posts or fetch their post-only image URLs.
   After B accepts A's friend request, both reload the feed and see each other's posts.
   Removing the friendship hides those posts and revokes image access on the next request.
3. Refresh/restart the API: database relation and disk bytes remain.
4. Anonymous GET /api/media/{id} returns 401. B cannot read A's unattached upload.
5. B cannot attach A's image to a new post (404), edit/delete A's post (403).
6. A deletes a post through Swagger: its image becomes private again unless
   another post or a current avatar still references it. A can still preview it.

Data: image bytes stay in disk/Compose volume, metadata in media_files,
users.avatar_media_id references the avatar and posts.media_id references the
post image. Deleting a post/resetting an avatar removes the binding, not the file.
Unused-upload cleanup and general file deletion remain separate work.

## Friends — what is actually implemented

Use two browsers or a regular + private window. Two tabs in the same browser
share a session cookie; they cannot represent A and B independently.
Use the same hostname (localhost:5173) throughout.

Friends accepts an exact username (for example Julie123), optionally prefixed
with @, or a numeric User ID. The input is a text field. Get each test user's ID
from GET /api/auth/me in Swagger (http://localhost:8000/docs) or
GET /api/users/by-username/{username}. A numeric ID is not an email. Usernames are currently case-sensitive; use the
exact spelling. A lookup/send failure is shown above the form.

| Test | Steps | Expected |
|---|---|---|
| Send | A enters B's username or numeric ID and sends | A's outgoing request appears |
| Receive | B opens/refreshes Friends | A appears in incoming requests |
| Accept | B clicks Accept; A refreshes | Both see the other in Friends; pending request disappears |
| Reject | Use a fresh pair/request; recipient clicks Reject | No friendship is created |
| Remove | Either user clicks Remove; both refresh | Relationship disappears for both |
| Duplicate | Sender submits the same pending request twice | Same request, no duplicate row |
| Reverse request | B tries sending to A while A's request is pending | 409 with conflict message; B can accept the incoming request |
| Already friends | A sends to an existing friend | 409, relationship unchanged |
| Self | A sends to A's own ID | 422 |
| Missing user | Send to an ID confirmed not to exist | 404 |
| Re-request | Remove a friendship, then send another request | A new pending state can be accepted again |
| Permission | A attempts POST /friends/requests/{id}/accept for A's outgoing request | 403; only the recipient can accept/reject |
| Reload | Refresh each browser after changes | State remains in PostgreSQL |
| Guest | Call the Friends API without login | 401 |

Friends currently refresh on page load/after your own actions. The recipient may
need to refresh: live friend-request notifications are not implemented here.
Cancelling an outgoing request is not implemented. Chat messages, comments and
likes are not added by this patch. The /ws foundation and ping/pong are separate
from business notifications and chat delivery.

Existing backend friend tests cover send, list, accept, reject, separate pairs,
remove, self/missing user, repeated/reverse requests, already-friends, re-request
and usernames. Added frontend tests cover request/list rendering, accept/reject,
remove and showing the backend conflict message. These are unit/API tests;
the two-browser checklist above is the manual end-to-end acceptance.

## Automated checks

Use make test for database/migration consistency and the complete backend suite.
For just Friends:

```bash
cd packages/server
../../.venv/bin/python -m pytest tests/test_friends.py -q
```

For the frontend from the repo root:

```bash
make web-test
make web-typecheck
make web-lint
make web-build
```

Recorded validation for this increment: PostgreSQL 17 migration/schema checks
passed against the existing seeded database; Python 3.14 backend 47 passed,
including all 11 Friends API tests. Node 22 frontend 133 passed, including 4
Friends UI tests. Typecheck, lint and production build passed. One existing
Starlette/httpx deprecation warning remains. Browser two-account/Docker restart
acceptance is provided above and was not executed in this environment.


## Friends-only visibility increment

This update is applied after the Profile/post-images patch and requires no new
migration. It applies to existing as well as future posts. A refresh is needed in
other browsers; business-event realtime delivery has not been added.

The feed uses a single SQL visibility condition before ordering/limit: author or
confirmed friendship. Media reads reuse it, including after unfriend. Profile
avatars remain readable to logged-in users under the existing profile policy;
using the same image as an avatar intentionally also exposes those avatar bytes.
Unattached/non-avatar uploads remain private. Moderators have no special feed
read bypass here; existing moderation delete permissions are unchanged.

The Add a friend form now accepts text instead of a numeric-only input. It
resolves a username through GET /api/users/by-username/{username} and sends the
existing POST /api/friends/requests with the returned ID. Numeric IDs still work.
Unknown usernames, self requests and conflicts are shown; successful sending
shows Friend request sent. Opening an incoming request alone is not acceptance.

Acceptance: fresh A/B accounts → each sees only own posts → send request → still
private → accept → refresh both feeds → see both → remove friendship → refresh →
only own posts. Test the original post-only image URL before/after each state;
404 when not authorized, 200 for confirmed friends. A third unrelated account
must remain unable to see either user's private posts/images at every stage.
