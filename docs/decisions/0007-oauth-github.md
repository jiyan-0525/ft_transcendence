# ADR 0007 — GitHub OAuth sign-in and account linking

**Status:** accepted
**Date:** 2026-12-14

## Context

Module #12 (OAuth 2.0, 1 pt minor) requires one external provider alongside
email/password. The provider was an open decision (42 Intra, GitHub, or
Google) and the backend was unassigned in practice: by 2026-12-13 no branch
contained an OAuth route, model, or configuration, while the login page
already shipped a placeholder "Continue with GitHub" button. A (frontend lead
and content-backend owner) took the whole module — backend and frontend —
with B as reviewer, per the Week 4 exception in the project plan. This ADR
records the provider choice, the linking rules (decision D09), and two
storage decisions that constrain the implementation.

## Decision

1. **GitHub is the v1 provider; the schema stays generic.** Only
   `provider=github` is routed (others return 404), but `oauth_accounts`
   keys identity by `(provider, provider_subject)`, so a second provider
   later needs endpoints and config, not a migration.

2. **Two OAuth Apps, dev and prod.** GitHub allows exactly one authorization
   callback URL per app, so local development
   (`http://localhost:8000/api/auth/oauth/github/callback`, `localhost` —
   not `127.0.0.1`, so the session cookie matches the `localhost:5173`
   frontend) and production
   (`https://ft-transcendence-mhd0.onrender.com/api/auth/oauth/github/callback`)
   are separate apps with separate secrets. Secrets live only in a local
   `.env` or the Render dashboard environment; `render.yaml` declares
   placeholders only (`sync: false`).

3. **Identity is the provider subject; email never merges accounts (D09).**
   A returning linked subject signs in directly. A new subject creates an
   account only from a verified GitHub email (primary+verified preferred)
   with no existing local user. If that email already belongs to a password
   account, nothing is created or linked: the browser is sent back to sign
   in with the password and link explicitly from Settings
   (`start?mode=link`), which requires that authenticated session. Linking a
   subject already bound to another user fails with `already_linked`.
   Unlinking is refused (409) when the link is the user's only sign-in
   method.

4. **OAuth state is a database row, not a cookie.** `oauth_states` stores
   only the SHA-256 hash of a random state, its mode (`login`/`link`), the
   linking user where applicable, a 10-minute expiry, and a `used_at`
   stamp. The callback burns the state (commits `used_at`) before calling
   GitHub, so a state can never be replayed even if the exchange then fails.

5. **OAuth-only users get an unusable password hash plus a flag, not a
   nullable column.** `users.password_hash` stays NOT NULL. OAuth-created
   accounts store `hash_password(random)` (a valid Argon2id hash of a secret
   nobody knows) with `password_login_enabled=false`; password login then
   runs the dummy-hash path and fails generically. Making the column
   nullable was rejected for v1: `verify_password(password, None)` raises
   instead of returning False (measured), so nullable would require touching
   login, change-password, reset-password, and the admin step-up check —
   four auth paths — on the same day the module lands. Known limitation:
   an OAuth-only user cannot set an initial password yet (change-password
   requires the current one); revisit in Week 6 if time allows.

6. **Usernames are derived, then made unique.** The GitHub login is
   lower-cased with non-`[A-Za-z0-9_]` characters replaced by `_`, padded
   with the subject when under 3 characters, and suffixed with the subject
   on collision, so OAuth-created accounts always satisfy the username rule.

7. **Failures are redirects with stable codes.** Every callback outcome is a
   302 to the frontend (`/`, `/settings?oauth=linked`, or
   `/login|/settings?oauth_error=<code>`); the code enum and linking rules
   are the contract in `docs/protocol.md` §4.

## Consequences

- Module #12 becomes claimable once merged and demoed; dropping it stays
  possible (it is first in the plan's cut order, and 17 of 18 points remain
  above the 14-point requirement).
- `get_current_user` requires `email_verified`; OAuth-created accounts set
  it from GitHub's verified-email evidence, and accounts without a verified
  GitHub email are rejected rather than created unverified.
- The GitHub HTTP calls are isolated in `_exchange_code`,
  `_fetch_github_user`, and `_fetch_github_emails` using the existing
  `httpx` dependency, so tests monkeypatch them and never touch the network.
- Custody of the prod secret sits with whoever administers the Render
  service; rotating it means regenerating it in the prod OAuth App settings
  and updating the dashboard value.
