# Account security and platform administration

Base: `feat/media-storage` at `167dc48c192d67a40971fc023b6ea3922bf35c60`.
This patch is independent of Jinks' message/presence delivery work.

## Agreed behavior and defaults

- New accounts must verify their email before login (Julie confirmed 2026-12-05).
  The migration marks **existing accounts verified**; future registrations default false.
- Normal login: browser-session cookie, server expiry after `AUTH_SESSION_HOURS`
  (default 24 hours). Remember me: persistent cookie **and** server expiry after
  `AUTH_REMEMBER_DAYS` (default 30 days). Expiry is absolute, not sliding.
  Browser session restoration is browser-dependent; the database expiry always applies.
- Normal logout revokes only the current session. Password change/reset and
  confirmed email changes revoke **all** sessions and unused account-action links.
  Role/status changes also revoke all target sessions/links.
- The current password is required for password/email changes and admin mutations.
- A new email is not installed until the link sent to it is confirmed. The previous
  address remains the login address until then. Uniqueness is checked again by the
  database at confirmation; a concurrent claim returns 409 and preserves the old email.
- Verification links expire after 24 hours; reset/email-change links after 30 minutes.
  `VERIFICATION_HOURS` and `RESET_MINUTES` are configurable.
- Tokens have 256 bits of randomness, are purpose-bound, one-use and stored as
  SHA-256 digests. Emails carry tokens in URL **fragments**, not query strings;
  the page removes the fragment and requires an explicit confirmation POST.
- Forgot-password/resend replies are generic for unknown, inactive, already-verified
  or rate-limited accounts. SMTP delivery runs after the generic response.
- Database throttles: login 30/15 minutes; registration 10/hour/address; reset/resend
  5/hour/address/purpose with 60-second cooldown; credential changes 10/15 minutes;
  admin step-up 30/15 minutes. Email changes also have a 60-second cooldown.
  These are per-account controls, not a replacement for deployment-wide abuse limits.
- Cookies remain HttpOnly, SameSite=Lax and Secure in production. Mutations check
  trusted Origin; cross/same-site browser requests without Origin are rejected.
  CLI clients without browser origin metadata remain supported.

## API

All mutation requests are JSON. Password fields are never returned or logged.

| Method | Route | Input/result |
| --- | --- | --- |
| POST | `/api/auth/login` | `email`, `password`, optional `remember_me` |
| POST | `/api/auth/verification-email` | `email`; generic 202 |
| POST | `/api/auth/verify-email` | `token`; 204 |
| POST | `/api/auth/forgot-password` | `email`; generic 202 |
| POST | `/api/auth/reset-password` | `token`, `new_password`; 204, clear browser cookie |
| POST | `/api/auth/change-password` | `current_password`, `new_password`; 204, clear cookie |
| POST | `/api/auth/change-email` | new `email`, `current_password`; 202 |
| POST | `/api/auth/confirm-email-change` | `token`; 204, clear cookie |
| GET | `/api/admin/users` | Admin only; `q`, `offset`, `limit` (max 100) |
| GET | `/api/admin/users/{id}` | Admin only; account fields including email |
| PATCH | `/api/admin/users/{id}` | Admin password; allowed profile fields, verified email-change request, avatar reset, role/status |
| DELETE | `/api/admin/users/{id}` | Admin password; logical deletion with retained history |
| GET | `/api/admin/content` | ADMIN/MODERATOR content management; see completion handoff |
| POST | `/api/admin/users/{id}/revoke-sessions` | Admin password; 204 |
| GET | `/api/admin/audit` | Admin only; recent successful administrative actions |

`UserResponse` now includes `email_verified`. Public Profile responses still exclude
email. `ADMIN`/`MODERATOR`/`USER` are platform roles; community OWNER/MEMBER are not
accepted by role-management endpoints. Moderators can enter content management,
but user/email/role/session management and audit remain ADMIN-only.

The final active verified administrator cannot be disabled, demoted or logically
deleted. Admin changes and first-admin bootstrap share an advisory transaction
lock before rechecking the actor and counting effective administrators. Successful
mutations are audited; passwords, raw tokens and private messages are excluded.
An active administrator role cannot be granted to an unverified account.

There is no staff override for reading private conversations. Logical deletion
retains account identities, content, message history and referenced files rather
than physically removing them. The current policy and new administration UI/API
are defined in [administration completion](admin-completion.md). Permanent erasure,
anonymization and retention deadlines remain separate decisions.

## Run locally

From the tested media branch, with a clean working tree:

```bash
git switch feat/media-storage
git switch -c feat/account-security-admin
git apply --check ~/Downloads/transcendence-account-security-admin.patch &&
git apply ~/Downloads/transcendence-account-security-admin.patch
make up && make migrate && make test && make web-test
make dev-all
```

No new Python/Node package is required. `make up` now also starts Mailpit.
Open **http://localhost:8025** to read development emails. They stay in this local
inbox; they are not sent to real Outlook/Gmail accounts. Existing `.env` files may
omit the new settings: development defaults use localhost SMTP port 1025 and links
back to http://localhost:5173.

New accounts: register, open the verification email in Mailpit, follow its link,
click Confirm, then log in. A GET from an email link scanner does not consume a token.

Settings offers password/email changes. The login page links to forgot-password and
verification resend. Successful password changes/reset require login again.

## First administrator

There is deliberately no public "make me Admin" endpoint and no default admin
password. Bootstrap an **existing active verified account** once, from the repo root:

```bash
PYTHONPATH=packages/server .venv/bin/python -m app.bootstrap_admin --email YOUR_LOGIN_EMAIL
```

Replace `YOUR_LOGIN_EMAIL` with your own login email. The command refuses while an
active administrator already exists. It revokes that account's old sessions/links
and records a bootstrap audit entry. Sign in again and open **Administration** from
the account menu. Later promotions happen through that protected UI.

## SMTP and HTTPS deployment

`make stack-up` uses the existing local HTTPS app at https://localhost:8443 and SMTP
host `mailpit` inside Compose. API startup still runs migrations. Local Mailpit is
for development/testing; real email delivery requires your relay's settings:

- `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM`, `SMTP_STARTTLS`
  for a directly run API. Passwords belong in `.env`, never the repository.
- Compose uses `SMTP_HOST_CONTAINER` as its relay hostname. Other SMTP settings carry
  through. `STACK_PUBLIC_APP_URL` and `STACK_AUTH_ALLOWED_ORIGIN` default to local HTTPS.
- A real public deployment also needs the correct Caddy host/certificate configuration.
  Production email links must use HTTPS. Authenticated SMTP requires STARTTLS and
  certificate validation; port 465 implicit TLS is not implemented (use STARTTLS relay).

Registration/email-change SMTP failures roll back account/token changes and return
503. Forgot-password/resend delivery failures retain a generic response and log only
a generic failure message; request another link after the cooldown. Background email
delivery is not a durable queue and does not retry automatically after process failure.

## Verify with two browser sessions

| Check | Expected |
| --- | --- |
| New registration, login before verification | 403; no authenticated session issued |
| Verify, repeat same link, use expired link | First succeeds; replay/expired link fails |
| Resend verification | New link works, previous link no longer works |
| Normal login vs Remember me | Persistent cookie only when selected; server TTL matches |
| Wrong current password for account changes | 403; credentials/session unchanged |
| Change password with two sessions open | Both old sessions fail; new password works |
| Forgot password for unknown address | Same visible 202 message as eligible account |
| Reset password while a WebSocket is connected | Old sessions fail; socket closes at next session recheck |
| Request new email | Old email remains valid until confirmed |
| Confirm new email, old-email login | New email works; old login fails; all old sessions invalid |
| USER or MODERATOR calls admin API directly | 403, regardless of UI |
| Admin changes role or disables account | Target sessions invalidated; fresh login reflects role/status |
| Two admins concurrently demote themselves | Exactly one succeeds; one active admin remains |
| Admin guesses someone else's conversation | 404; private history stays participant-only |
| Change last active administrator | 409; no role/status change |

Automated checks cover API flows, SMTP MIME transport to a local test server,
admin concurrency, verification/reset token misuse, cross-device revocation and
WebSocket cleanup. Full Docker/real-provider/browser acceptance must be run locally;
this environment has no Docker executable and no working browser binary.

## WebSocket handoff

Keep **one** `/ws` route and **one** hub: the media branch's `app/realtime.py`
provides Session/Origin checks, registration, bounded queues and cleanup. New
credential/admin actions revoke sessions in the database; its periodic session
check closes affected sockets. An integration test covers password-reset disconnect.

Jinks' `feat/chat-realtime` at `720762919af4a123e4965615cd585e05425ea3bd`
contains another `/ws` and a separate `app/hub.py`; it does not yet publish chat
messages. Merge its domain work by adaptation, not by registering both routers.

Responsibilities agreed for the handoff:

- Julie/B: Session validation, Origin checks, registration/cleanup, deployment.
- Jinks/C: persisted message/notification delivery, presence aggregation and reconnect
  recovery. REST history/inbox remains the source of truth.
- Existing async transport method is `await hub.send_user(user_id, event_type, payload)`
  from `app.realtime`. Call it only after committing domain writes, in an async context.
  Event names/payloads still need one shared contract; this patch does not invent them.


## Verification record

- 95 backend tests passed, including independent-transaction admin concurrency and
  a password reset closing an already-connected WebSocket.
- 155 frontend tests passed; typecheck, lint and production build passed.
- Clean database upgrade to `b702e9f1a043` passed with no Alembic schema drift.
- Old integration database upgraded with a pre-existing account/session: the account
  became verified and the previous session still authenticated successfully.
- Compose YAML syntax checked; Docker runtime/browser/real-provider delivery are
  local acceptance steps, not claimed as executed here.

Primary references: [Mailpit Docker setup](https://mailpit.axllent.org/docs/install/docker/)
and [OWASP password reset guidance](https://cheatsheetseries.owasp.org/cheatsheets/Forgot_Password_Cheat_Sheet.html).
