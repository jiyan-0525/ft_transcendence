import { ApiError } from '@/lib/api'
import { useAuthStore } from '@/stores/auth'
import type {
  CreateListingInput,
  ListingCategory,
  ListingCondition,
  ListingFilters,
  ListingListResponse,
  ListingMediaResponse,
  ListingResponse,
  ListingSort,
  ListingStatus,
  UpdateListingInput,
} from '@/types/marketplace'

type StoredListing = Omit<ListingResponse, 'is_mine'>

let nextListingId = 100
let nextMediaId = 500
let mockMediaStore = new Map<number, ListingMediaResponse & { ownerId: number }>()
let mockListings: StoredListing[] = []

const SELLERS = {
  alice: { seller_id: 1, seller_username: 'alice', seller_public_id: 'USR-ALIC-0001' },
  bob: { seller_id: 2, seller_username: 'bob', seller_public_id: 'USR-BOB0-0002' },
} as const

function seedItem(
  id: number,
  seller: keyof typeof SELLERS,
  title: string,
  description: string,
  price_cents: number,
  category: ListingCategory,
  condition: ListingCondition,
  location: string,
  status: ListingStatus,
  photo: string,
  created_at: string,
  updated_at = created_at,
): StoredListing {
  return {
    id,
    ...SELLERS[seller],
    seller_avatar_url: null,
    title,
    description,
    price_cents,
    currency: 'EUR',
    category,
    condition,
    location,
    status,
    media: [{ id, url: `/mock/marketplace/${photo}`, content_type: 'image/jpeg', width: 800, height: 600 }],
    created_at,
    updated_at,
  }
}

export function resetMockMarketplace() {
  nextListingId = 100
  nextMediaId = 500
  mockMediaStore = new Map()
  mockListings = [
    seedItem(
      1, 'bob', 'Keychron K2 Mechanical Keyboard',
      'Tactile brown switches, wireless + USB-C cable included. Used for one semester.',
      6500, 'electronics', 'like_new', 'Heilbronn Campus', 'AVAILABLE',
      'keychron-k2-keyboard.jpg', '2026-12-01T10:00:00.000Z',
    ),
    seedItem(
      2, 'alice', 'The C Programming Language (2nd Edition)',
      'Clean pages, no highlights. Great companion for Common Core projects.',
      2000, 'books', 'good', 'Bildungscampus Library', 'AVAILABLE',
      'c-programming-book.jpg', '2026-12-02T14:30:00.000Z',
    ),
    seedItem(
      3, 'bob', 'IKEA Adjustable Desk Lamp',
      'Warm white LED bulb included, clamp mount fits standard desks.',
      1200, 'furniture', 'good', 'Sontheim', 'SOLD',
      'ikea-desk-lamp.jpg', '2026-12-03T09:15:00.000Z', '2026-12-04T11:00:00.000Z',
    ),
  ]
}

resetMockMarketplace()

const apiErr = (status: number, code: ApiError['code'], message: string) =>
  new ApiError({ code, message, status })

function requireActor() {
  const user = useAuthStore.getState().user
  if (!user) throw apiErr(401, 'UNAUTHENTICATED', 'Authentication required.')
  return user
}

function findListing(id: number) {
  const index = mockListings.findIndex((it) => it.id === id)
  if (index === -1) throw apiErr(404, 'NOT_FOUND', 'Listing not found.')
  return { index, item: mockListings[index]! }
}

const toResponse = (item: StoredListing, viewerId: number): ListingResponse => ({
  ...item,
  media: [...item.media],
  is_mine: item.seller_id === viewerId,
})

const SORTERS: Record<ListingSort, (a: StoredListing, b: StoredListing) => number> = {
  oldest: (a, b) => a.created_at.localeCompare(b.created_at) || a.id - b.id,
  price_asc: (a, b) => a.price_cents - b.price_cents || b.id - a.id,
  price_desc: (a, b) => b.price_cents - a.price_cents || b.id - a.id,
  newest: (a, b) => b.created_at.localeCompare(a.created_at) || b.id - a.id,
}

export async function listListings(f: ListingFilters = {}): Promise<ListingListResponse> {
  const actor = requireActor()
  const page = f.page ?? 1
  const limit = f.limit ?? 12

  if (f.minPriceCents !== undefined && f.maxPriceCents !== undefined && f.minPriceCents > f.maxPriceCents) {
    throw apiErr(422, 'INVALID_PAYLOAD', 'Minimum price cannot exceed maximum price.')
  }

  const needle = f.q?.trim().toLowerCase()
  const seller = f.sellerUsername?.trim()
  const matched = mockListings
    .filter(
      (it) =>
        (!needle || `${it.title} ${it.description} ${it.location ?? ''}`.toLowerCase().includes(needle)) &&
        (!f.category || it.category === f.category) &&
        (!f.condition || it.condition === f.condition) &&
        (!f.status || it.status === f.status) &&
        (!seller || it.seller_username === seller) &&
        (f.minPriceCents === undefined || it.price_cents >= f.minPriceCents) &&
        (f.maxPriceCents === undefined || it.price_cents <= f.maxPriceCents),
    )
    .sort(SORTERS[f.sort ?? 'newest'])

  const offset = (page - 1) * limit
  const slice = matched.slice(offset, offset + limit)
  return {
    items: slice.map((it) => toResponse(it, actor.id)),
    total: matched.length,
    page,
    limit,
    has_more: offset + slice.length < matched.length,
  }
}

export async function getListing(id: number): Promise<ListingResponse> {
  return toResponse(findListing(id).item, requireActor().id)
}

export async function uploadListingImage(file: File): Promise<{ id: number; url: string }> {
  const actor = requireActor()
  const id = nextMediaId++
  const url =
    typeof URL.createObjectURL === 'function'
      ? URL.createObjectURL(file)
      : `https://example.test/mock-media/${id}`
  mockMediaStore.set(id, { id, url, content_type: file.type || 'image/png', width: 800, height: 600, ownerId: actor.id })
  return { id, url }
}

function resolveMedia(mediaIds: number[], ownerId: number): ListingMediaResponse[] {
  return mediaIds.map((id) => {
    const existing = mockMediaStore.get(id)
    if (!existing || existing.ownerId !== ownerId) throw apiErr(404, 'NOT_FOUND', 'Image not found.')
    const { ownerId: _, ...media } = existing
    return media
  })
}

export async function createListing(input: CreateListingInput): Promise<ListingResponse> {
  const actor = requireActor()
  const now = new Date().toISOString()
  const item: StoredListing = {
    id: nextListingId++,
    seller_id: actor.id,
    seller_username: actor.username,
    seller_public_id: `USR-${actor.username.slice(0, 4).toUpperCase()}-${actor.id}`,
    seller_avatar_url: null,
    title: input.title.trim(),
    description: input.description.trim(),
    price_cents: input.priceCents,
    currency: input.currency,
    category: input.category,
    condition: input.condition,
    location: input.location?.trim() || null,
    status: 'AVAILABLE',
    media: resolveMedia(input.mediaIds ?? [], actor.id),
    created_at: now,
    updated_at: now,
  }
  mockListings = [item, ...mockListings]
  return toResponse(item, actor.id)
}

export async function updateListing(id: number, input: UpdateListingInput): Promise<ListingResponse> {
  const actor = requireActor()
  const { index, item: cur } = findListing(id)
  if (cur.seller_id !== actor.id) throw apiErr(403, 'FORBIDDEN', 'Only the owner can perform this action.')

  const media =
    input.mediaIds === undefined
      ? cur.media
      : input.mediaIds.map((mid) => cur.media.find((m) => m.id === mid) ?? resolveMedia([mid], actor.id)[0]!)

  const updated: StoredListing = {
    ...cur,
    title: input.title !== undefined ? input.title.trim() : cur.title,
    description: input.description !== undefined ? input.description.trim() : cur.description,
    price_cents: input.priceCents ?? cur.price_cents,
    currency: input.currency ?? cur.currency,
    category: input.category ?? cur.category,
    condition: input.condition ?? cur.condition,
    location: input.location !== undefined ? input.location?.trim() || null : cur.location,
    status: input.status ?? cur.status,
    media,
    updated_at: new Date().toISOString(),
  }
  mockListings[index] = updated
  return toResponse(updated, actor.id)
}

export const updateListingStatus = (id: number, status: ListingStatus) => updateListing(id, { status })

export async function deleteListing(id: number): Promise<void> {
  const actor = requireActor()
  const { item } = findListing(id)
  if (item.seller_id !== actor.id && actor.role !== 'MODERATOR' && actor.role !== 'ADMIN') {
    throw apiErr(403, 'FORBIDDEN', 'You do not have permission for this action.')
  }
  mockListings = mockListings.filter((it) => it.id !== id)
}
