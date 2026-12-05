> Updated by the Profile/WebSocket increment: avatars now have a checked user binding.
> See [the current integration guide](websocket-foundation.md); the original delivery below describes the storage baseline.

# Shared image storage — first delivery

Implemented: authenticated multipart upload, validated/re-encoded JPEG/PNG/WebP,
private retrieval, PostgreSQL metadata and durable local/Compose storage.
This is the shared storage layer. Profile/avatar and post attachment bindings are
next steps owned by their domain developers; they are not implemented here.

## Contract

`POST /api/media`, multipart field **file**, with the existing session cookie.
Do not manually set Content-Type: the browser adds the multipart boundary.

```ts
const form = new FormData()
form.append('file', selectedFile)
const response = await fetch('/api/media', {
  method: 'POST', credentials: 'include', body: form,
})
if (!response.ok) throw new Error('Upload failed')
const media = await response.json()
// media.id is the future attachment reference; media.url is for owner preview.
```

201 response (snake_case):

```json
{"id":1,"owner_id":7,"content_type":"image/png","size_bytes":78,"width":4,"height":3,"created_at":"2026-11-29T12:00:00Z","url":"/api/media/1"}
```

`GET /api/media/{id}` returns image bytes. Use `<img src={media.url}>` on the
same origin. Session cookies are sent automatically. Storage paths and client
filenames are never exposed. No static/public upload directory is served.

- 401: missing/expired session.
- 403: untrusted Origin on upload.
- 404: absent image, missing disk file or another user's private upload.
- 413 (`PAYLOAD_TOO_LARGE`): encoded input/output exceeds limit or pixels exceed limit.
- 415 (`UNSUPPORTED_MEDIA_TYPE`): unsupported, animated, damaged or non-image data.
- 422: missing multipart file field.

Defaults: 5 MiB input and processed output, 20 million pixels, one still image per
request. File extension and declared MIME are untrusted; Pillow verifies/decodes
the content and re-encodes pixels, discarding EXIF and trailing data. SVG, GIF,
PDF and animations are excluded in this delivery.

## Access rules for D and Jiyan

Uploads are **private and unattached**. Knowing an ID never grants access, even
to another administrator. Owner previews work immediately; cross-user viewing
requires the domain binding below. Do not replace this with a client-controlled
`public` flag.

1. D adds an avatar reference and binds a media ID only after verifying it belongs
   to the current user. Jiyan does the same for post attachments.
2. A domain binding must authorize every shared read: avatar/profile visibility
   or post PUBLIC/FRIENDS/COMMUNITY visibility. Extend `read_image` to consult
   those real bindings, including anonymous public reads only if agreed.
3. Unattached uploads retain owner-only access. A post's author must not attach
   another user's private upload. Deletion/replacement must respect valid references.

There is intentionally no delete endpoint yet: binding/reference rules must be
implemented first to avoid deleting images still used by an avatar or post.
Unused-file cleanup, quotas and process-crash orphan reconciliation are follow-up
work. Ordinary DB/write failures remove the newly written file; disk and database
cannot form one atomic transaction across a process crash.

## Storage and startup

Apply this patch to master `b2c3bff` (or a compatible descendant), then:

```bash
make setup
make up
make migrate
make test
make dev-all
```

Development defaults to `<repo>/data/uploads` (ignored by Git and Docker builds).
Optional root `.env`: MEDIA_ROOT (absolute directory), MEDIA_MAX_BYTES,
MEDIA_MAX_PIXELS. The API process needs write access to that directory.

`make stack-up` mounts `media_data` at `/var/lib/transcendence/uploads` in the API
container and migrates automatically. `make stack-down` preserves volumes. Do not
use Compose `down -v` if you want to keep uploads/database. Back up the database
and uploads volume together. Restarting/rebuilding the API retains image bytes.

This migration descends from `8e808924404d`. The separate chat branch currently
also descends from that revision. When integrating both, resolve multiple Alembic
heads with a reviewed merge revision (`alembic merge heads`); do not edit a
migration already applied by teammates.

## Verification

New PostgreSQL API tests cover all three formats, login and ownership isolation,
new client sessions, random filenames, forged MIME/extension, invalid/truncated
files, byte/pixel limits, Origin checks, trailing-data removal, missing disk files
and cleanup after DB commit failure. Run the normal migration/schema and full
backend test checks before merging. Docker/browser restart checks should also be
performed on the team's Docker environment.

Validation for this patch: clean PostgreSQL 17.12 database, full migration chain,
`alembic check` (no drift), and full backend pytest suite: **35 passed**. One
upstream Starlette/httpx deprecation warning was emitted. The repository deploys
PostgreSQL 16 in Docker/CI; Docker and browser restart checks were not run here.
