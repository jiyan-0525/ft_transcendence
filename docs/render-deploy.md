# Deploying on Render (prepared, not yet deployed)

## Topology

One Render **Web Service** serves both layers from a single origin, plus one
managed **Render Postgres** database in the same region:

| Piece | How |
|---|---|
| Frontend | Built with Vite (`VITE_USE_MOCKS=false`, `VITE_API_URL=/api`) and served by FastAPI from `FRONTEND_DIST` with SPA fallback (`app/main.py`) |
| Backend | The same uvicorn process; `/api/*` and `/ws` are handled before the SPA fallback |
| Database | Render Postgres; the service gets `DATABASE_URL` from `fromDatabase` (internal URL) |
| Migrations | `alembic upgrade head` runs at container start, before uvicorn binds `$PORT` (Render injects `PORT`, default 10000) |

This keeps the current same-origin assumptions intact: session cookies
(`SameSite=Lax`), the `AUTH_ALLOWED_ORIGIN` check, no CORS middleware needed,
and the in-memory single-process WebSocket hub (`app/realtime.py`).

Files: `render.yaml` (Blueprint) and `deploy/render.Dockerfile` (combined
image; build context is the repository root). The local `deploy/api.Dockerfile`,
`deploy/web.Dockerfile`, and Caddy stack remain for local development.

## Deploy steps (when ready)

1. Commit and push `render.yaml`, `deploy/render.Dockerfile`, and the code
   changes (`frontend_dist` setting, SPA serving, `postgres://` URL
   normalization, absolute default WebSocket URL).
2. In the Render Dashboard: **Blueprints → New Blueprint Instance**, select
   this repo/branch, and apply.
3. Fill in the prompted values:
   - `AUTH_ALLOWED_ORIGIN` and `PUBLIC_APP_URL`: the service's public URL,
     e.g. `https://ft-transcendence.onrender.com` (no trailing slash; adjust
     if Render suffixed the URL).
   - Mail: either set `BREVO_API_KEY` (Brevo HTTP API over HTTPS; also set
     `SMTP_FROM` to a Brevo-verified sender — this is the free-plan path), or
     fill `SMTP_*` for a real relay on a paid instance (587 + STARTTLS — the
     mailer has no implicit-TLS 465 support).
4. Wait for the first deploy; `GET /api/health` is the health check. Visit
   the service URL and register a test account.

## Free-plan limitations (current `render.yaml` uses `plan: free`)

- The web service sleeps when idle (first visit after idle is slow) and the
  filesystem is ephemeral: uploads in `/app/data/uploads` are lost on
  redeploy/restart. Point `MEDIA_ROOT` at a persistent disk (paid only) to
  keep images.
- **Free services cannot send SMTP** (ports 25/465/587 blocked; 25 is blocked
  on every plan), but HTTPS is open: with `BREVO_API_KEY` set the mailer
  sends verification/reset mail through the Brevo HTTP API instead, so
  registration works on free. Without it (and without a paid instance using
  SMTP 587) registration fails with "Email delivery is unavailable" and no
  account is created.
- Free Postgres is 1 GB and **expires 30 days after creation** (14-day grace
  period to upgrade before deletion).

## Scaling notes

Keep one instance and one uvicorn worker: the WebSocket connection hub is
in-memory per process, and uploaded files are local. The media advisory lock
in PostgreSQL already serializes storage writes across workers, but files
themselves are not shared.

## Local verification of the combined image

```bash
docker build -f deploy/render.Dockerfile -t ft-transcendence:render .
docker run --rm -p 10000:10000 \
  -e DATABASE_URL=postgresql+psycopg://user:pass@host:5432/db \
  -e APP_ENV=production \
  -e AUTH_ALLOWED_ORIGIN=http://127.0.0.1:10000 \
  -e PUBLIC_APP_URL=http://127.0.0.1:10000 \
  ft-transcendence:render
# then: curl http://127.0.0.1:10000/api/health  and  curl http://127.0.0.1:10000/
```

`alembic upgrade head` at startup needs a reachable database; without one
the container exits before serving (expected). Note that with
`APP_ENV=production` the mailer requires an HTTPS `PUBLIC_APP_URL` (the
Render URL satisfies this); use `APP_ENV=development` for a local
register/verify test over plain HTTP.
