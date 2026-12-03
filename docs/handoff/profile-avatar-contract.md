# Profile and avatar API contract (Week 2 draft)

**Status:** Draft for review by Julie (B). Owner of the frontend side: A (Jiyan).
This expands the "Planned users API" in [protocol §5](../protocol.md#5-users-and-friendships)
for the Week 2 profile page. Nothing here is implemented yet.

Conventions follow [protocol §2](../protocol.md#2-conventions): UTF-8 JSON, snake_case
fields, the error envelope `{ "error": { code, message, requestId } }`, and the
session cookie for identity. Writes pass `require_trusted_origin`.

---

## 1. Goals

- The profile page lives at `/profile/:username` (frontend route, already in `appRoutes.tsx`).
- A signed-in user can read any profile by username and edit their own bio.
- Every user has an avatar. Users without an uploaded picture get the default avatar.

## 2. Profile object

```json
{
  "id": 7,
  "username": "anna",
  "bio": "Photographer, coffee lover.",
  "avatar_url": "/api/users/anna/avatar?v=3",
  "created_at": "2026-11-20T10:00:00Z",
  "is_me": false
}
```

| Field | Type | Notes |
|---|---|---|
| `id` | int | Needed for friend requests (`POST /api/friends/requests` takes `user_id`). |
| `username` | string | Unique, 3–50 chars. |
| `bio` | string or null | Max 500 characters. `null` when empty. |
| `avatar_url` | string or null | `null` means the default avatar: the frontend shows the initials fallback in `Avatar`. |
| `created_at` | datetime | ISO 8601, UTC. |
| `is_me` | bool | `true` when the profile belongs to the session user. |

**Never returned on public profiles:** `email`, `password_hash`, `role`, `is_active`.
Email is only visible to the account owner via `GET /api/auth/me` (D01).

## 3. Endpoints

| Method | Path | Auth | Result |
|---|---|---|---|
| `GET` | `/api/users/:username` | session | 200 profile object. 404 if unknown. |
| `PATCH` | `/api/users/me` | session + origin | Body `{ "bio": "..." }`. 200 with the updated profile object. |
| `PUT` | `/api/users/me/avatar` | session + origin | Multipart, field `file`. 200 with the updated profile object. |
| `DELETE` | `/api/users/me/avatar` | session + origin | 200 with the updated profile object. Back to the default avatar. |
| `GET` | `/api/users/:username/avatar` | session | 200 image bytes with the right `Content-Type`. 404 if no uploaded avatar. |

Notes:

- `:username` is used instead of `:id`. This matches the frontend route and the
  implemented endpoint (see §7, decision 1).
- `PATCH` accepts only `bio` in Week 2. Changing the username is out of scope because it
  breaks profile links.
- Unknown fields → `422` (`extra="forbid"`, like the other request bodies).
- `avatar_url` contains a `v=` version so browsers refresh after an upload. The version
  is derived from `avatar_updated_at` (or an equivalent counter).

## 4. Avatar upload rules

| Rule | Value |
|---|---|
| Max size | 2 MB → `413` |
| Allowed types | JPEG, PNG, WebP. Check **magic bytes**, not the client MIME type → `415` |
| Stored size | Re-encode to 256×256 px, square crop (**decision needed**: server-side resize vs. store as-is) |
| Storage | Outside the web root, random file name, path kept in the `users` row |
| Replacing | The old file is deleted or orphaned in the same request |
| Delete | Removes the file and clears the path; `avatar_url` becomes `null` |

Suggested new error codes (not in protocol §2.3 yet): `FILE_TOO_LARGE` (413) and
`UNSUPPORTED_MEDIA_TYPE` (415). **Decision needed**: add them to the stable code list.

## 5. Database (proposal for a new migration)

| Table | Change |
|---|---|
| `users` | add `bio VARCHAR(500) NULL` |
| `users` | add `avatar_path VARCHAR(255) NULL` (relative path inside the storage volume) |
| `users` | add `avatar_updated_at TIMESTAMPTZ NULL` (drives the `v=` parameter) |

Keep the migration additive and nullable so existing users need no backfill.
Tests should cover: unknown username (404), private fields hidden, bad magic bytes (415),
oversize file (413), replacing an avatar, and deleting an avatar.

## 6. Frontend plan (A)

- `GET /api/users/:username` drives the page. Mock data stays on until the endpoint exists.
- The page shows the avatar, username, bio, and friend actions. "Add friend" uses `id`.
- Edit form: bio only, with `PATCH /api/users/me`.
- Avatar: `Avatar` shows the picture when `avatar_url` is set and initials otherwise.

## 7. Open decisions

1. ~~Path parameter~~ **Decided: `:username`.** A (Jiyan) has chosen it to match the frontend route and the implemented `GET /api/users/{username}`; protocol §5 is updated to match. Julie (B) can still object in review.
2. ~~Server-side resize~~ **Decided (A, 29.11): store the original, enforce only the 2 MB limit.** Resizing needs Pillow, which is a new dependency. Revisit if storage or page weight becomes a problem.
3. ~~Two new error codes~~ **Decided: add `FILE_TOO_LARGE` (413) and `UNSUPPORTED_MEDIA_TYPE` (415)** to the code map in `app/errors.py`. Protocol §2.3 still needs them.
4. ~~Avatar route~~ **Decided: keep `GET /api/users/:username/avatar`**, not `/api/media`. The `/api/media` route can be added later if files other than avatars need storage.
5. Bio limit: 500 characters (proposed).
