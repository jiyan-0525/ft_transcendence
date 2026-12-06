# Week 3 Handoff for D / E (Draft)

Owner: A (Jiyan)  
Status: Draft for Week 4 ramp-up  
Last updated: 2026-12-06

This document summarizes what is already available after Week 3 work, and what D/E still need from B/C before they can fully integrate.

## 1. What Is Ready Now (A / Frontend)

### Frontend foundation
- App shell and routing: `packages/web/src/appRoutes.tsx`, `packages/web/src/components/layout/AppShell.tsx`
- Auth state and route guard: `packages/web/src/stores/auth.ts`, `packages/web/src/components/auth/RequireAuth.tsx`
- API client (envelope + `ApiError`): `packages/web/src/lib/api.ts`
- Media upload helper (supports progress callback): `packages/web/src/lib/media.ts`

### Reusable UI components (`packages/web/src/components/ui/`)
`Alert`, `Avatar`, `Badge`, `Button`, `Card`, `Dropdown`, `EmptyState`, `FormField`, `Input`, `Modal`, `Spinner`, `Tabs`, `Textarea` (all with tests).

Use these components first before adding page-local styled controls. Shared tokens/styles are in `packages/web/src/style.css`.

### Working reference pages (real API patterns)
- Feed (text/image post, like, delete own post, comments): `packages/web/src/pages/FeedPage.tsx`
- Profile / profile edit (avatar upload, preview, progress, remove avatar, bio): `packages/web/src/pages/ProfilePage.tsx`, `packages/web/src/pages/ProfileEditPage.tsx`
- Friends and messages: `packages/web/src/pages/FriendsPage.tsx`, `packages/web/src/pages/MessagesPage.tsx`

### Current limitations (important)
- `VITE_USE_MOCKS=true` still renders mock/placeholder behavior for some flows. Real integration must be tested with `VITE_USE_MOCKS=false`.
- Blog routes exist but are still placeholders (`/blog`, `/blog/:slug`). There is no blog backend contract merged on `master` yet.
- Community, events, and marketplace routes are placeholders.

## 2. API Conventions D/E Should Follow

- Base URL: `/api` (Vite proxy in dev). Frontend client sends requests with `credentials: "include"`.
- Success response: `{ data, meta? }`
- Error response: `{ error: { code, message, details? } }`
- Frontend should use `packages/web/src/lib/api.ts` (`ApiError`) and avoid custom fetch/error shapes.

### Media upload (existing pattern)
- Upload image: `POST /api/media` (`multipart/form-data`, field name: `file`)
- Response `data` includes media ID and URL (used by profile/feed flows)
- Create post with image: `POST /api/posts` with `{ "body": "...", "media_ids": [<media_id>] }`

## 3. Suggested Week 4 Task Packs

### D — Communities (Frontend)
- Replace planned placeholders in `packages/web/src/appRoutes.tsx`:
  - `/communities`
  - `/communities/:slug`
- Suggested pages/features:
  - Community list + create community
  - Community detail (description, members, posts)
  - Join/leave actions
  - Member role display/actions (based on backend permissions)
- Reuse components: `Card`, `Button`, `Input`, `Textarea`, `Modal`, `EmptyState`, `Tabs`, `Avatar`, `Badge`, `Alert`, `Spinner`

### E — Marketplace (Frontend)
- Replace planned placeholders in `packages/web/src/appRoutes.tsx`:
  - `/marketplace`
  - `/marketplace/new`
  - `/marketplace/:id`
- Suggested pages/features:
  - Listing browse/filter/sort/pagination
  - Create/edit listing
  - Listing detail
  - Mark as sold / status display
  - Image upload/preview
- Reuse `uploadImage()` and existing form/UI components

## 4. What D/E Need from B (Backend / Platform)

### B1. Blog backend contract (required before A can finish blog end-to-end)
A can build blog UI now, but real publish/edit/delete/draft flows depend on B providing the API contract and backend implementation.

Needed:
- Data model and migrations for blog articles (draft/published state, author, timestamps, slug or ID strategy)
- Endpoints (names/payloads to be confirmed by B), for example:
  - list published articles (and optionally my drafts)
  - get one article by slug/id
  - create draft/article
  - update article/draft
  - publish/unpublish
  - delete article
- Validation rules (title/body length, markdown handling, ownership/permissions)
- Error codes and response examples in the same API envelope

### B2. Communities backend (for D)
- Community CRUD endpoints
- Membership endpoints (join/leave/list members)
- Role/permission rules (owner/moderator/member) and enforcement
- Community posts endpoints (if community feed is included in Week 4)

### B3. Marketplace backend (for E)
- Listing CRUD endpoints
- Listing image binding rules (reuse `/api/media` or provide a clear alternative)
- Status transitions (e.g. active/sold) and permissions
- Browse filters/sort/pagination query contract

### B4. File/storage rules (shared)
- Confirm upload limits and accepted MIME types (already partially used in profile/feed)
- Confirm access control for media (public vs protected)
- Confirm delete/replace lifecycle behavior (orphan cleanup, quotas)

## 5. What D/E Need from C (Realtime / Chat / Notifications)

### C1. Notifications contract and delivery
Needed for Week 4/5 integration (and useful for D/E UX now):
- Notification data shape (id, type, actor, target, read state, timestamps)
- Endpoints for list/read/read-all (or equivalent)
- Realtime event names/payloads for notifications (WebSocket)

### C2. Realtime stability (Week 3 carry-over)
- Reconnect behavior and missed-message recovery
- Multi-tab presence/online-state consistency
- Clear frontend event contract for connection state (connected/reconnecting/offline)

### C3. Chat integration support for marketplace/community flows
- Confirm how to open/start a direct conversation from a listing/contact action (ID/endpoint flow)
- Confirm message payload shape for any "listing attached" or context message (if planned)

## 6. Coordination Notes (to avoid duplicate work)

- Do not re-implement profile/feed/media endpoints with a different contract.
- For any new module, document request/response examples before frontend integration starts.
- If backend contract changes, update this file (or a new handoff doc) in the same PR.
- Storage-related backend changes should be reviewed by B (ownership rule).

## 7. Quick Frontend Checks

```bash
# Start backend (terminal 1)
make dev

# Start frontend (terminal 2, real API mode)
make web-dev
# or run backend + frontend together: make dev-all
```

```bash
# From packages/web
cd packages/web
npm install
npm run typecheck
npm run lint
npm run test
```
