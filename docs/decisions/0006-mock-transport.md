# ADR 0006 — Mock transport for the frontend

**Status:** accepted
**Date:** 2026-11-29

## Context

The UI has to be built and tested before the backend exposes the matching
endpoints. Auth and the text-post API were implemented server-side first, and
friendships followed. Profiles and messages are still contracts in
`docs/handoff/` and `docs/protocol.md`. Waiting for each endpoint would block
every page, and pointing the UI at a half-built API makes failures ambiguous: is
the page wrong or the endpoint missing?

[ADR 0005](0005-frontend-client-layer.md) already chose a single REST entry
point (`lib/api.ts`) and a swappable auth transport. This ADR records how that
transport seam works, how new clients follow it, and what it deliberately does
not do.

## Decision

**One interface, two implementations, one compile-time switch.** Pages never
learn which implementation is active.

```
pages/*, stores/* ──→ authClient / profileClient   (interface from lib/)
                          ├── realClient → lib/api.ts → fetch → FastAPI
                          └── mockClient → lib/mock/* → in-memory state
```

1. **The interface lives next to the switch.** `lib/auth.ts` exports
   `AuthClient`; `lib/profile.ts` exports `ProfileClient`. Methods take and
   return domain models (`User`, `Profile`), never wire shapes.
2. **The real implementation maps at the boundary.** It calls `api.get/post/…`
   and passes the response through `lib/mappers.ts`, so snake_case stays in
   `types/`.
3. **The mock implementation behaves like the server, not like a stub.** It
   reuses domain rules (`validatePassword`), throws the same `ApiError` with the
   same `code`/`status`, and keeps state in module-level variables:
   - `lib/mock/auth.ts`: `users` array, `sessionUserId` standing in for the
     session cookie, two seeded accounts (`alice@example.com` / `bob@example.com`,
     password `Password123456789!`), reset by `resetMockAuth()`.
   - `lib/mock/profile.ts`: `Map<username, ProfileResponse>`; a profile is
     created on first read, so any username demos; `is_me` is derived from the
     mock session rather than stored; avatar upload goes through
     `FileReader.readAsDataURL()` so the UI exercises a real file read.
4. **The switch is an environment constant.**
   `useMocks = import.meta.env.VITE_USE_MOCKS !== 'false'`. Vite substitutes the
   value at dev-server start or build time. Mocks are on by default, so a
   missing variable never sends traffic to an API that may not exist yet.
5. **Mock mode degrades honestly.** It does not pretend every feature works:
   - `pages/FeedPage.tsx` disables posting and says "Start the real API to
     publish posts."
   - `stores/auth.ts` does not open `/ws` in mock mode, because no `/ws` exists.
6. **Tests rely on the default.** Component and route tests run with
   `useMocks === true`, so they need no backend and no database.
   `resetMockAuth()` / `resetMockProfiles()` isolate state between tests.

## How to add a new client

1. Add the wire type (`types/api.ts`) and the domain model (`types/models.ts`)
   or a dedicated file such as `types/profile.ts`.
2. Add the mapper in `lib/mappers.ts`.
3. Declare `XClient` in `lib/x.ts` with a real and a mock implementation.
4. Export `xClient = useMocks ? mockClient : realClient`.
5. Import only `xClient` from pages/stores.
6. Add a mock-level test for the rules you copied from the server.

`lib/profile.ts` is the reference implementation of these steps.

## Modes and commands

| Command | `VITE_USE_MOCKS` | Backend needed |
|---|---|---|
| `cd packages/web && npm run dev` | unset → mocks on | no |
| `make web-dev`, `make dev-all` | `false` | yes, on port 8000 |
| `make web-test` | `true` | no |
| `deploy/web.Dockerfile` build | `false` (explicit `ENV`) | yes at runtime |

## Consequences

- Components contain no mock branches, so there is one UI to reason about and
  no drift between a "mock UI" and a "real UI".
- The UI is demoable and testable without a backend; switching to the real API
  is one environment variable.
- Rules are duplicated on purpose. Mock behaviour can drift from the server
  (for example a new server-side length limit). The mock is a development aid,
  never a specification; `docs/handoff/` and `docs/protocol.md` remain the
  contract.
- Mock state is in memory: a reload signs the user out and discards bio/avatar
  changes. That is expected, not a bug.
- `npm run build` without `VITE_USE_MOCKS=false` bakes the mock in. Never ship or
  demo a locally built `dist/`; use `make stack-up` or set the variable.
- Because the switch is a compile-time constant, a production bundle can drop
  the unused branch, but this is not relied on. A mock module left in a bundle
  carries no credentials.

## Alternatives considered

- **Mock branches inside each component.** Rejected: two UIs drift, and the
  branching leaks into every page.
- **Mock Service Worker (MSW).** A good fit for larger teams: it intercepts
  `fetch` at the network layer and keeps the client code free of mock imports.
  Rejected for now because it adds a service worker, an extra build step and a
  separate handler format for a single-developer project that already has one
  tested seam.
- **Point the UI at the real API only.** Rejected: blocked work while endpoints
  are still contracts, and ambiguous failures during demos.
