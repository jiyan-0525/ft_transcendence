# Week 3 Handoff for D / E (draft)

Owner: A (Jiyan). Status: draft for Week 4 ramp-up.  
Scope: what is already ready in `master`/current frontend, and what D/E can build on.

## 1. What is ready now

### Frontend foundation
- App shell + routing: `packages/web/src/appRoutes.tsx`, `packages/web/src/components/layout/AppShell.tsx`
- Auth store/guards: `packages/web/src/stores/auth.ts`, `packages/web/src/components/auth/RequireAuth.tsx`
- API client (envelope + `ApiError`): `packages/web/src/lib/api.ts`
- Media upload helper (supports progress callback): `packages/web/src/lib/media.ts`

### Reusable UI components (`packages/web/src/components/ui/`)
`Alert`, `Avatar`, `Badge`, `Button`, `Card`, `Dropdown`, `EmptyState`, `FormField`, `Input`, `Modal`, `Spinner`, `Tabs`, `Textarea` (+ tests).

Use these before adding page-local styled controls. Tokens are defined in `packages/web/src/style.css`.

### Working reference pages
- Feed (real API mode): `packages/web/src/pages/FeedPage.tsx` (text/image post, like, delete own post, comments)
- Profile/Profile edit: `packages/web/src/pages/ProfilePage.tsx`, `packages/web/src/pages/ProfileEditPage.tsx`
- Friends/Messages: `packages/web/src/pages/FriendsPage.tsx`, `packages/web/src/pages/MessagesPage.tsx`

## 2. API conventions (follow existing behavior)

- Base URL: `/api` (Vite proxy in dev). Client uses `credentials: "include"`.
- Success: `{ data, meta? }`. Error: `{ error: { code, message, details? } }` (see `packages/web/src/lib/api.ts`).
- Media: upload with `POST /api/media` (`multipart/form-data`, field `file`) -> returns media `{ id, url, ... }`.
- Posts: `POST /api/posts` with `{ body, media_ids }` (`media_ids` contains uploaded media ID).
- Do not introduce parallel request/response shapes; reuse `api`/`ApiError`.

## 3. Suggested Week 4 task packs

### D — Communities (frontend)
- Replace planned placeholders in `appRoutes.tsx` (`/communities`, `/communities/:slug`).
- Pages: list/create community, community detail, join/leave, member list/roles UI, community posts.
- Reuse: `Card`, `Button`, `Input`, `Textarea`, `Modal`, `EmptyState`, `Tabs`, `Avatar`, `Badge`.
- Needs backend contract from B/D owner: community CRUD, membership, roles, community posts.

### E — Marketplace (frontend)
- Replace planned placeholders (`/marketplace`, `/marketplace/new`, `/marketplace/:id`).
- Pages: listing browse/filter/sort/page, create/edit listing, listing detail, mark sold, image upload.
- Reuse `uploadImage()` for images and existing form/UI components.
- Needs backend contract from B/E owner: listing CRUD, images, status, filters/pagination.

## 4. Integration notes / risks

- `VITE_USE_MOCKS=true` renders mock/placeholder behavior for some flows; real integration should be verified with `VITE_USE_MOCKS=false`.
- Blog routes are still placeholders; server blog API is not present on `master` (coordinate before building blog UI on real endpoints).
- Keep new modules consistent with existing error/loading/empty states (`Alert`/`EmptyState`/`Spinner`).
- Any storage/media behavior changes must be reviewed with B (module ownership rule).

## 5. How to run (frontend)

```bash
npm install
make dev
# or: npm run dev -w packages/web
```

Checks:
```bash
npm run typecheck -w packages/web
npm run lint -w packages/web
npm run test -w packages/web
```
