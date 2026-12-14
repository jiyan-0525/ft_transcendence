import { useEffect, useState } from 'react'
import { ApiError, api, type RequestOptions } from '@/lib/api'
import { useMocks } from '@/lib/auth'
import { uploadImage } from '@/lib/media'
import * as mock from '@/lib/mock/marketplace'
import type {
  CreateListingInput,
  Listing,
  ListingFilters,
  ListingListResponse,
  ListingPage,
  ListingResponse,
  ListingStatus,
  UpdateListingInput,
} from '@/types/marketplace'

export const mapListing = (d: ListingResponse): Listing => ({
  id: d.id,
  sellerId: d.seller_id,
  sellerUsername: d.seller_username,
  sellerPublicId: d.seller_public_id,
  sellerAvatarUrl: d.seller_avatar_url,
  title: d.title,
  description: d.description,
  priceCents: d.price_cents,
  currency: d.currency,
  category: d.category,
  condition: d.condition,
  location: d.location,
  status: d.status,
  media: d.media.map(({ content_type: contentType, ...rest }) => ({ ...rest, contentType })),
  isMine: d.is_mine,
  createdAt: d.created_at,
  updatedAt: d.updated_at,
})

export const mapListingPage = (d: ListingListResponse): ListingPage => ({
  items: d.items.map(mapListing),
  total: d.total,
  page: d.page,
  limit: d.limit,
  hasMore: d.has_more,
})

const WIRE_FIELDS: Array<[keyof UpdateListingInput, string]> = [
  ['title', 'title'],
  ['description', 'description'],
  ['priceCents', 'price_cents'],
  ['currency', 'currency'],
  ['category', 'category'],
  ['condition', 'condition'],
  ['location', 'location'],
  ['status', 'status'],
  ['mediaIds', 'media_ids'],
]

const toWirePayload = (input: UpdateListingInput) =>
  Object.fromEntries(
    WIRE_FIELDS.filter(([k]) => input[k] !== undefined).map(([k, wire]) => [wire, input[k]]),
  )

function buildQuery(f: ListingFilters): string {
  const params = new URLSearchParams()
  const pairs: Array<[string, string | number | undefined]> = [
    ['q', f.q?.trim()],
    ['category', f.category],
    ['condition', f.condition],
    ['status', f.status],
    ['seller_username', f.sellerUsername?.trim()],
    ['min_price_cents', f.minPriceCents],
    ['max_price_cents', f.maxPriceCents],
    ['sort', f.sort],
    ['page', f.page],
    ['limit', f.limit],
  ]
  for (const [k, v] of pairs) if (v !== undefined && v !== '') params.set(k, String(v))
  const qs = params.toString()
  return qs ? `?${qs}` : ''
}

const realClient = {
  list: async (filters: ListingFilters = {}, options?: RequestOptions) =>
    mapListingPage(await api.get<ListingListResponse>(`/listings${buildQuery(filters)}`, options)),
  get: async (id: number, options?: RequestOptions) =>
    mapListing(await api.get<ListingResponse>(`/listings/${id}`, options)),
  create: async (input: CreateListingInput) =>
    mapListing(
      await api.post<ListingResponse>('/listings', {
        ...toWirePayload(input),
        location: input.location ?? null,
        media_ids: input.mediaIds ?? [],
      }),
    ),
  update: async (id: number, input: UpdateListingInput) =>
    mapListing(await api.patch<ListingResponse>(`/listings/${id}`, toWirePayload(input))),
  updateStatus: async (id: number, status: ListingStatus) =>
    mapListing(await api.post<ListingResponse>(`/listings/${id}/status`, { status })),
  remove: async (id: number) => {
    await api.delete<void>(`/listings/${id}`)
  },
  uploadImage,
}

export type MarketplaceClient = typeof realClient

const mockClient: MarketplaceClient = {
  list: async (filters = {}) => mapListingPage(await mock.listListings(filters)),
  get: async (id) => mapListing(await mock.getListing(id)),
  create: async (input) => mapListing(await mock.createListing(input)),
  update: async (id, input) => mapListing(await mock.updateListing(id, input)),
  updateStatus: async (id, status) => mapListing(await mock.updateListingStatus(id, status)),
  remove: mock.deleteListing,
  uploadImage: mock.uploadListingImage,
}

export const marketplaceClient: MarketplaceClient = useMocks ? mockClient : realClient

export const errorMessage = (error: unknown, fallback: string): string =>
  error instanceof ApiError ? error.message : fallback

export function useListing(id: number | null) {
  const [listing, setListing] = useState<Listing | null>(null)
  const [loading, setLoading] = useState(id !== null)
  const [error, setError] = useState('')

  useEffect(() => {
    if (id === null) return
    if (!Number.isInteger(id) || id <= 0) {
      setError('Invalid listing ID.')
      setLoading(false)
      return
    }
    const controller = new AbortController()
    setLoading(true)
    setError('')
    void marketplaceClient
      .get(id, { signal: controller.signal })
      .then((item) => !controller.signal.aborted && setListing(item))
      .catch((err: unknown) => {
        if (!controller.signal.aborted) setError(errorMessage(err, 'Could not load this listing.'))
      })
      .finally(() => !controller.signal.aborted && setLoading(false))
    return () => controller.abort()
  }, [id])

  return { listing, setListing, loading, error }
}
