import type { BadgeTone } from '@/components/ui'

export type ListingCategory =
  | 'electronics'
  | 'books'
  | 'furniture'
  | 'clothing'
  | 'sports'
  | 'musical_instruments'
  | 'other'

export type ListingCondition = 'new' | 'like_new' | 'good' | 'fair'
export type ListingStatus = 'AVAILABLE' | 'RESERVED' | 'SOLD'
export type ListingCurrency = 'EUR' | 'USD' | 'GBP'
export type ListingSort = 'newest' | 'oldest' | 'price_asc' | 'price_desc'

type MediaBase = { id: number; url: string; width: number; height: number }
export type ListingMediaResponse = MediaBase & { content_type: string }
export type ListingMedia = MediaBase & { contentType: string }

type ListingCore = {
  id: number
  title: string
  description: string
  currency: ListingCurrency
  category: ListingCategory
  condition: ListingCondition
  location: string | null
  status: ListingStatus
}

/** Wire shapes returned by FastAPI `/api/listings` (snake_case). */
export type ListingResponse = ListingCore & {
  seller_id: number
  seller_username: string
  seller_public_id: string
  seller_avatar_url: string | null
  price_cents: number
  media: ListingMediaResponse[]
  is_mine: boolean
  created_at: string
  updated_at: string
}

/** Frontend domain model (camelCase). */
export type Listing = ListingCore & {
  sellerId: number
  sellerUsername: string
  sellerPublicId: string
  sellerAvatarUrl: string | null
  priceCents: number
  media: ListingMedia[]
  isMine: boolean
  createdAt: string
  updatedAt: string
}

type PageMeta = { total: number; page: number; limit: number }
export type ListingListResponse = PageMeta & { items: ListingResponse[]; has_more: boolean }
export type ListingPage = PageMeta & { items: Listing[]; hasMore: boolean }

export type ListingFilters = {
  q?: string
  category?: ListingCategory
  condition?: ListingCondition
  status?: ListingStatus
  sellerUsername?: string
  minPriceCents?: number
  maxPriceCents?: number
  sort?: ListingSort
  page?: number
  limit?: number
}

export type CreateListingInput = {
  title: string
  description: string
  priceCents: number
  currency: ListingCurrency
  category: ListingCategory
  condition: ListingCondition
  location?: string | null
  mediaIds?: number[]
}

export type UpdateListingInput = Partial<CreateListingInput> & { status?: ListingStatus }

const toOptions = <T extends string>(labels: Record<T, string>) =>
  (Object.entries(labels) as Array<[T, string]>).map(([value, label]) => ({ value, label }))

export const CATEGORY_LABELS: Record<ListingCategory, string> = {
  electronics: 'Electronics',
  books: 'Books & study',
  furniture: 'Furniture & home',
  clothing: 'Clothing',
  sports: 'Sports & outdoors',
  musical_instruments: 'Musical instruments',
  other: 'Other',
}

export const CONDITION_LABELS: Record<ListingCondition, string> = {
  new: 'New',
  like_new: 'Like new',
  good: 'Good',
  fair: 'Fair',
}

export const STATUS_LABELS: Record<ListingStatus, string> = {
  AVAILABLE: 'Available',
  RESERVED: 'Reserved',
  SOLD: 'Sold',
}

export const STATUS_TONES: Record<ListingStatus, BadgeTone> = {
  AVAILABLE: 'success',
  RESERVED: 'warning',
  SOLD: 'neutral',
}

export const CURRENCY_SYMBOLS: Record<ListingCurrency, string> = { EUR: '€', USD: '$', GBP: '£' }

export const SORT_LABELS: Record<ListingSort, string> = {
  newest: 'Newest first',
  oldest: 'Oldest first',
  price_asc: 'Price: low to high',
  price_desc: 'Price: high to low',
}

export const CATEGORY_OPTIONS = toOptions(CATEGORY_LABELS)
export const CONDITION_OPTIONS = toOptions(CONDITION_LABELS)
export const STATUS_OPTIONS = toOptions(STATUS_LABELS)
export const SORT_OPTIONS = toOptions(SORT_LABELS)
export const CURRENCY_OPTIONS = (Object.entries(CURRENCY_SYMBOLS) as Array<[ListingCurrency, string]>).map(
  ([value, symbol]) => ({ value, label: `${value} (${symbol})` }),
)

export const formatListingPrice = (priceCents: number, currency: ListingCurrency): string =>
  priceCents === 0 ? 'Free' : `${CURRENCY_SYMBOLS[currency]}${(priceCents / 100).toFixed(2)}`

export function parsePriceToCents(raw: string): number | null {
  const normalized = raw.trim().replace(',', '.')
  if (!/^\d+(\.\d{1,2})?$/.test(normalized)) return null
  const cents = Math.round(Number(normalized) * 100)
  return cents <= 100_000_000 ? cents : null
}
