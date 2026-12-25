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
- **Blog is implemented on `feat/design-system-week3`**: editor, Markdown preview, drafts, publish, edit, cover image and delete (`/api/articles`, see `docs/0612_blog-architecture-guide.md`).
- **Marketplace backend is merged on `master` (#34)** (`/api/listings`, see `docs/protocol.md` §9). The community, event and marketplace pages are implemented on `master`; no planned placeholders remain.

## 2. API Conventions D/E Should Follow

- Base URL: `/api` (Vite proxy in dev). Frontend client sends requests with `credentials: "include"`.
- Success response: returns the JSON object, array, or `{ items, total, page, limit, has_more }` directly (matching existing FastAPI routes).
- Error response: `{ error: { code, message, requestId } }` (see `packages/server/app/errors.py`).
- Frontend should use `packages/web/src/lib/api.ts` (`ApiError`) and avoid custom fetch/error shapes.

### Media upload (existing pattern)
- Upload image: `POST /api/media` (`multipart/form-data`, field name: `file`)
- Response JSON includes `id`, `url`, `content_type`, `size_bytes`, `width`, `height` (used by profile/feed/blog/marketplace flows)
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

### First tickets (Week 4 start, from PLAN §8 Week 4)

Backend contracts for these tickets come from B (section 4). Start with the UI
against mock data, then switch to the real API once B's contract is merged.

| Owner | Ticket | Done when |
| --- | --- | --- |
| D | Community list page with search by name | `/communities` lists communities from `GET` list contract, with empty and error states |
| D | Create community form | Name/description validated on the client and server error shown inline |
| D | Community detail page | `/communities/:slug` shows description, members and posts placeholders |
| D | Join / leave action | Button state follows membership; errors use `ApiError` |
| D | Role badge on members | Owner/member shown with `Badge`; no client-side permission decisions |
| E | Listing browse grid | `/marketplace` shows cards with image, price and status, using `Card` and `EmptyState` |
| E | Listing create/edit form | Title, price, description and image upload via `uploadImage()` |
| E | Listing detail page | `/marketplace/:id` shows status and a "Mark as sold" action for the seller |
| E | Filter and sort controls | Status/sort values stored in the URL query, so reload keeps them |

### Interfaces for D (implemented)

| File | What it contains |
| --- | --- |
| `packages/web/src/types/communities.ts` | `Community`, `CommunityMember`, `CommunityRole`, `CommunityVisibility` (snake_case DTOs) |
| `packages/web/src/lib/communities.ts` | One function per contract route: `listCommunities` (search, scope, sort, pages), `createCommunity`, `getCommunity`, `updateCommunity`, `archiveCommunity`, `joinCommunity`, `leaveCommunity`, `listCommunityMembers`, `removeCommunityMember`, `transferOwnership`, `listCommunityPosts`; slugs are URL-encoded |
| `packages/web/src/lib/mock/communities.ts` | Sample communities and members, consistent with each other (`member_count`, owners, viewer role as alice) |

Finalised: these files match the implemented API in [the community API contract](community-api-contract.md), including the page envelopes and every management operation (edit, archive, remove member, transfer, community posts).

## 4. What D/E Need from B (Backend / Platform)

### B1. Blog backend contract (implemented in PR #35)
Implemented in `packages/server/app/articles.py` (`GET /api/articles`, `GET /api/articles/{slug_or_id}`, `POST /api/articles`, `PATCH /api/articles/{article_id}`, `POST /api/articles/{article_id}/publish`, `DELETE /api/articles/{article_id}`) with migration `563c6a09b43f_add_articles_table.py`. See `docs/0612_blog-architecture-guide.md`.

### B2. Communities contract and implementation handoff (for D)
B / Julie owns the API contract and reviews data, permissions and files.
D implements the community models, migration, business endpoints, tests and UI.

See [the community API contract](community-api-contract.md) for all ten lifecycle
routes, the additional paginated community-post read, examples and acceptance
checks. Community roles are OWNER / MEMBER only. All communities are PUBLIC:
users search by name or community ID and join directly, without an application,
invitation or OWNER approval. Do not add a PRIVATE visibility option.

Existing communities.ts DTOs, client functions and mock data are proposals.
Update their pagination envelopes and management operations together in D's
implementation PR. Events remain independent; do not add membership checks to RSVP.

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
