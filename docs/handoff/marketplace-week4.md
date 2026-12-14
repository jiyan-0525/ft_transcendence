# Marketplace — Week 4 Delivery Handoff (Role E)

**Owner:** E (`wedu`)  
**Branch:** `feat/marketplace`  
**Status:** Week 4 full-stack implementation complete (backend + migration + frontend + tests)

---

## 1. Delivered scope

### Backend (`packages/server/`)
- **Models (`app/models.py`)**:
  - `Listing` (`listings` table) with check constraints for `price_cents` (`0..100_000_000`), `currency` (`EUR`, `USD`, `GBP`), `category`, `condition`, `status` (`AVAILABLE`, `RESERVED`, `SOLD`), and composite indexes `(status, category, price_cents)` and `(created_at, id)`.
  - `ListingMedia` (`listing_media` table) linking up to 4 ordered `media_files` per listing (`ON DELETE CASCADE` on listing, `ON DELETE RESTRICT` on media).
- **Alembic migration**: `migrations/versions/4e7b91c2d503_add_marketplace_listings.py` (revises `c813a0d4f672`).
- **Media lifecycle & access integration (for B review)**:
  - `app/media.py`: allows authenticated users to read `GET /api/media/{id}` when bound to a `ListingMedia` row.
  - `app/media_lifecycle.py`: `referenced()` includes `ListingMedia`; listing create/update/delete acquire `storage_lock(db)` and call `bind_media()` / `release_media()`.
- **Routes (`app/marketplace.py`, registered in `app/main.py`)**:
  - `GET /api/listings` — keyword search (`q` with escaped `ILIKE`), filters (`category`, `condition`, `status`, `seller_username`, `min_price_cents`, `max_price_cents`), sorting (`newest`, `oldest`, `price_asc`, `price_desc`), and pagination (`page`, `limit`, `total`, `has_more`).
  - `POST /api/listings` — create listing with up to 4 owned `media_ids`.
  - `GET /api/listings/{id}` — listing detail with `is_mine` flag and ordered media.
  - `PATCH /api/listings/{id}` — seller-only partial edit + safe image replacement/reordering.
  - `POST /api/listings/{id}/status` — seller-only status transition (`AVAILABLE`, `RESERVED`, `SOLD`).
  - `DELETE /api/listings/{id}` — seller, `MODERATOR`, or `ADMIN` delete with media reference release.
- **Tests**: `tests/test_marketplace.py`.

### Frontend (`packages/web/`)
- **Types & helpers**: `src/types/marketplace.ts` (wire DTOs, camelCase models, price formatting/parsing).
- **Client & mock transport**: `src/lib/marketplace.ts` and `src/lib/mock/marketplace.ts` (follows ADR 0005/0006 `VITE_USE_MOCKS` switching).
- **Pages & routes (`src/appRoutes.tsx`, `src/lib/documentTitle.ts`)**:
  - `/marketplace` (`MarketplacePage.tsx`) — browse grid, All / My listings tabs, search/category/condition/status/price filters, sort, pagination.
  - `/marketplace/new` and `/marketplace/:id/edit` (`ListingEditorPage.tsx`) — create/edit form with validation and multi-image upload/preview/remove via shared `/api/media`.
  - `/marketplace/:id` (`ListingDetailPage.tsx`) — photo gallery, seller card, status buttons, delete confirmation modal, and "Message seller" action (opens `/messages/:conversationId` via existing `POST /api/conversations`, or displays the API error with seller profile link until C's Week 5 D02 non-friend first-contact lands).
- **Tests**: `src/pages/MarketplacePages.test.tsx`.

---

## 2. Verification commands

```bash
# Backend (requires PostgreSQL running via `make up`)
make up
make migrate
make test

# Frontend
make web-lint
make web-typecheck
make web-test
make web-build
```

---

## 3. Coordination notes for Week 5
- **B (Media review)**: please review the 2-line additions in `app/media.py` and `app/media_lifecycle.py` for shared storage ownership compliance.
- **C (Contact seller)**: once non-friend first-contact messaging (D02) is available, `POST /api/listings/{id}/contact` can wrap conversation creation + listing context attachment directly.
- **E (Week 5)**: unified permission-aware `/api/search` and `/search` UI across users, posts, communities, events and listings.
