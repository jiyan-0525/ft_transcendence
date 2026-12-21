# Platform administration completion

Status: implemented on `feat/admin-completion`, based on `feat/feed-profile-shares` at `dd59fb9` (PR #43). It therefore includes the Event and Feed contracts as dependencies. This document describes the administration delta only.

## Roles and boundaries

| Capability | USER | MODERATOR | ADMIN |
| --- | --- | --- | --- |
| Manage own content | Yes | Yes | Yes |
| Enter `/admin` content management | No | Yes | Yes |
| Inspect site posts/comments, published articles, listings and events for moderation | No staff privilege | Yes | Yes |
| Remove posts/comments/articles/listings | Own resources only | Yes | Yes |
| Cancel an upcoming event for moderation, with a reason | Organizer only | Yes | Yes |
| Edit another event or access its participant roster/remove participants | No | No | No |
| Search users, inspect email, edit profile, deactivate/delete accounts, revoke sessions, assign platform roles | No | No | Yes |
| Read someone else's conversations | No | No | No |
| Gain a community's OWNER role automatically | No | No | No |

Content moderation is an explicit exception to normal friendship-based post reading. It is not a general media or private-chat bypass. A staff role does not make the user an event organizer or community owner. Event organizers keep their existing management rights.

## Account edits

`PATCH /api/admin/users/{user_id}` accepts `current_password` plus any of:

- `username`: the same 3–50 character alphanumeric/underscore rule as registration; uniqueness enforced.
- `bio`: at most 500 characters; null/empty clears the field.
- `role`: `USER`, `MODERATOR`, `ADMIN`.
- `is_active`: enable/disable an account that has not been logically deleted.
- `reset_avatar: true`: return to the default avatar; existing shared-file reference/cleanup rules apply. Arbitrary avatar paths or another user's upload cannot be assigned here.
- `email`: request an email change. It does **not** overwrite the current email or directly set verification status. A one-use link goes to the proposed new email and is consumed through existing `POST /api/auth/confirm-email-change`. Until then, the current verified email remains valid. Confirmation revokes existing sessions. Existing per-user email-change cooldown applies. Delivery failure rolls back the edit and returns 503.

Unknown fields (including `email_verified`, `password_hash`, `public_id`) are rejected. Null is allowed only for `bio`. Username/email conflicts return 409. Role/status changes revoke sessions and unused account tokens. Profile-only edits do not unnecessarily sign users out. Email confirmation uses the existing mailer, so local Mailpit works without real SMTP.

Admin user list/detail retain their existing formats, adding `bio` and `deleted_at`. User emails and administration audit records remain ADMIN-only. Mutations require trusted Origin and the administrator's current password, with the existing attempt limit. Passwords and raw account tokens are never put in audit changes.

## Logical account deletion

`DELETE /api/admin/users/{user_id}` takes JSON `{ "current_password": "..." }` and returns 204. Repeating deletion is harmless. The UI requires a separate confirmation.

This is a retained-data deletion policy, **not permanent erasure**:

1. Set `deleted_at` and `is_active=false`. Revoke sessions and all unused verification/reset/email-change tokens.
2. Do not physically delete the user row. Keep email, username and public ID reserved. Normal PATCH and bootstrap cannot restore a logically deleted account.
3. Hide the user's Profile, Feed/Profile content, authored posts/articles/listings/events and avatar reads from other ordinary users through active-author checks. Hide authored comments as well. Staff moderation may still inspect retained site content.
4. Remove friendships and post likes; close pending friend requests as REJECTED. Keep request history and participant-only message history. Neither staff nor other users acquire access to the retained conversations; sending new messages still requires the existing friendship permission.
5. Cancel future scheduled events organized by this user, cancel their current registrations and persist participant notifications in the same transaction. The original event and cover remain retained. Notification targets for the deleted organizer may be unavailable to ordinary readers.
6. Cancel the user's GOING registrations in other future events to release capacity. Preserve past attendance history.
7. Retain authored content, referenced files, notifications and audit records. No automatic permanent purge/anonymization or retention deadline is introduced here. Unreferenced-file cleanup continues to use the existing collector.

The database enforces `deleted_at IS NULL OR NOT is_active`. Admin account mutations and first-admin bootstrap share an advisory transaction lock to protect the last effective administrator. A verified active administrator must always remain.

RSVP/withdrawal and logical deletion also share an account-scoped transaction lock. If RSVP finishes first, deletion cancels that registration; if deletion finishes first, an already-started RSVP is rejected after rechecking account state. The Event row lock continues to protect capacity. Thus deleting a user cannot leave a concurrent RSVP holding a place.

## Content management API

`GET /api/admin/content?type=all&q=keyword&author_id=123&page=1&limit=20`

- `type`: `all`, `post`, `comment`, `article`, `listing`, `event`.
- Optional `q` searches the relevant content text (title plus article/listing/event body where applicable). SQL LIKE wildcard input is escaped.
- Optional numeric `author_id`; page >= 1, limit 1–100.
- Response: `{ items, total, page, limit, has_more }`. Sort: newest creation time, then type and ID for deterministic ties.
- Each item includes `type`, `id`, plain `text`, public author `{ id, username, public_id }`, `author_deleted`, `created_at`, `media_urls`, and `action: { method, path, enabled }`.
- Published articles only; private drafts, messages, conversations, passwords, tokens and emails are excluded.
- A separate scoped image route, `GET /api/admin/content/{kind}/{content_id}/media/{media_id}`, checks that the image actually belongs to that resource. It cannot retrieve an arbitrary unbound upload, avatar, draft image or another resource's image. Responses are private/no-store and nosniff. Normal `/api/media/{media_id}` permissions remain intact.

The content panel renders text literally, does not execute Markdown/HTML, filters/paginates server-side and confirms destructive actions. It uses existing domain endpoints:

| Kind | Action |
| --- | --- |
| Post | `DELETE /api/posts/{id}` |
| Comment | `DELETE /api/comments/{id}` |
| Article | `DELETE /api/articles/{id}` |
| Listing | `DELETE /api/listings/{id}` |
| Event | `POST /api/events/{id}/cancel` with a nonblank reason |

Staff removal is recorded in AdminAudit in the same transaction as the domain deletion. Event moderation notifies current attendees and the organizer (without duplication/self-notifications). Staff cannot edit another event, see its participant roster, or remove individual participants. Past and already-cancelled event actions are disabled; retaining event history is intentional.

## Frontend integration

- Header/menu `/admin` entry and route guard allow ADMIN and MODERATOR.
- ADMIN sees Users and Content sections. MODERATOR sees only Content; its component does not mount or request `/api/admin/users`.
- USER is denied both at the route and API levels.
- User panel supports profile edits, verified email-change requests, avatar reset, logical deletion and existing roles/status/session actions.
- Existing components (Card/Input/Button/Alert/Modal) are reused. Confirmation dialogs trap focus and restore it on close.
- Browser tests keep native Node Request and AbortController/AbortSignal in the same realm. This fixes React Router navigation in Node 22 + jsdom without weakening application cancellation.

## Verification

Backend tests cover profile edits/validation, email confirmation, duplicate identities, session/token revocation, hidden content and avatar access, retained private message history, protected last-admin deletion/demotion, moderation image scoping, event cancellation/permissions/audits, independent-transaction rollback and concurrent RSVP versus account deletion in both lock orders. Existing migration metadata check also covers the new revision.

Frontend tests cover staff entry, USER denial, absence of user/email fetches for moderators, confirmation before deletion, existing-domain action routing and profile/email requests. Existing account-security tests remain in place.

Run from the repository root:

```sh
make up && make migrate && make test && make web-test
npm --prefix packages/web run typecheck
npm --prefix packages/web run lint
npm --prefix packages/web run build
make dev-all
```

Manual checks with ADMIN, MODERATOR and USER accounts:

1. ADMIN edits another user's username/bio/avatar; verify Profile/header after refresh. Request a new email and confirm through Mailpit at http://localhost:8025; verify the old address works until confirmation and sessions expire afterwards.
2. MODERATOR enters `/admin`, sees only content, previews a post image and removes content. Direct calls to `/api/admin/users` and `/api/admin/audit` must return 403.
3. USER cannot enter `/admin` or call content administration. ADMIN/MODERATOR cannot read a conversation between two other accounts.
4. ADMIN deletes a test account; its browsers lose login, its profile/posts/avatar disappear to ordinary viewers, and past private messages remain readable only by the other participant. Future organized events are cancelled with notifications; future registrations release places.
5. Attempt to delete/demote/disable the final active verified ADMIN; expect 409. Deleted accounts cannot be reactivated through the UI/API.
6. MODERATOR cancels an upcoming event with a reason; organizer and current attendees receive persisted notices. Editing that event or reading its roster remains forbidden.

## Remaining integration boundaries

The community backend is not part of this branch. D must wire explicit moderation/archive permissions into community domain endpoints without assigning OWNER to staff, and resolve transfer/archive behavior before allowing deletion of a community owner account. Do not invent a community DELETE override against frontend mocks. Permanent account erasure, retention deadlines and deleted-account anonymization require a separate policy and migration. Live notification delivery continues to be Jinks' integration; this branch persists notifications transactionally.
