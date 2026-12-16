import { beforeEach, describe, expect, it } from 'vitest'
import { ApiError } from '@/lib/api'
import { mapListing, mapListingPage } from '@/lib/marketplace'
import {
  createListing,
  deleteListing,
  getListing,
  listListings,
  resetMockMarketplace,
  updateListing,
  updateListingStatus,
  uploadListingImage,
} from '@/lib/mock/marketplace'
import { useAuthStore } from '@/stores/auth'
import type { ListingResponse } from '@/types/marketplace'
import type { User } from '@/types/models'

const alice: User = {
  id: 1,
  email: 'alice@example.com',
  username: 'alice',
  role: 'USER',
  isActive: true,
  createdAt: new Date('2026-12-01T00:00:00.000Z'),
}

const bob: User = {
  id: 2,
  email: 'bob@example.com',
  username: 'bob',
  role: 'USER',
  isActive: true,
  createdAt: new Date('2026-12-01T00:00:00.000Z'),
}

const moderator: User = {
  id: 99,
  email: 'mod@example.com',
  username: 'mod_user',
  role: 'MODERATOR',
  isActive: true,
  createdAt: new Date('2026-12-01T00:00:00.000Z'),
}

describe('marketplace DTO mappers', () => {
  const sampleDto: ListingResponse = {
    id: 42,
    seller_id: 7,
    seller_username: 'wedu',
    seller_public_id: 'USR-WEDU-0007',
    seller_avatar_url: '/api/media/10',
    title: 'USB-C Hub',
    description: '7-in-1 aluminum hub',
    price_cents: 2999,
    currency: 'EUR',
    category: 'electronics',
    condition: 'like_new',
    location: 'Heilbronn',
    status: 'AVAILABLE',
    media: [
      {
        id: 11,
        url: '/api/media/11',
        content_type: 'image/webp',
        width: 1200,
        height: 900,
      },
    ],
    is_mine: true,
    created_at: '2026-12-06T12:00:00.000Z',
    updated_at: '2026-12-06T13:00:00.000Z',
  }

  it('maps snake_case ListingResponse to camelCase Listing', () => {
    const mapped = mapListing(sampleDto)
    expect(mapped).toEqual({
      id: 42,
      sellerId: 7,
      sellerUsername: 'wedu',
      sellerPublicId: 'USR-WEDU-0007',
      sellerAvatarUrl: '/api/media/10',
      title: 'USB-C Hub',
      description: '7-in-1 aluminum hub',
      priceCents: 2999,
      currency: 'EUR',
      category: 'electronics',
      condition: 'like_new',
      location: 'Heilbronn',
      status: 'AVAILABLE',
      media: [
        {
          id: 11,
          url: '/api/media/11',
          contentType: 'image/webp',
          width: 1200,
          height: 900,
        },
      ],
      isMine: true,
      createdAt: '2026-12-06T12:00:00.000Z',
      updatedAt: '2026-12-06T13:00:00.000Z',
    })
  })

  it('maps ListingListResponse pagination metadata', () => {
    const page = mapListingPage({
      items: [sampleDto],
      total: 15,
      page: 2,
      limit: 12,
      has_more: false,
    })
    expect(page.total).toBe(15)
    expect(page.page).toBe(2)
    expect(page.limit).toBe(12)
    expect(page.hasMore).toBe(false)
    expect(page.items).toHaveLength(1)
    expect(page.items[0]?.sellerUsername).toBe('wedu')
  })
})

describe('mock marketplace transport', () => {
  beforeEach(() => {
    resetMockMarketplace()
    useAuthStore.setState({ status: 'authenticated', user: alice })
  })

  it('rejects unauthenticated requests with 401 UNAUTHENTICATED', async () => {
    useAuthStore.setState({ status: 'guest', user: null })
    await expect(listListings()).rejects.toMatchObject({
      code: 'UNAUTHENTICATED',
      status: 401,
    })
  })

  it('supports keyword search, filters, sorting, and pagination', async () => {
    const byQuery = await listListings({ q: 'HEILBRONN' })
    expect(byQuery.total).toBe(1)
    expect(byQuery.items[0]?.title).toBe('Keychron K2 Mechanical Keyboard')

    const byPriceAsc = await listListings({ sort: 'price_asc' })
    expect(byPriceAsc.items.map((i) => i.price_cents)).toEqual([1200, 2000, 6500])

    const byPriceDesc = await listListings({ sort: 'price_desc' })
    expect(byPriceDesc.items.map((i) => i.price_cents)).toEqual([6500, 2000, 1200])

    const byOldestPage1 = await listListings({ sort: 'oldest', page: 1, limit: 2 })
    expect(byOldestPage1.items.map((i) => i.id)).toEqual([1, 2])
    expect(byOldestPage1.has_more).toBe(true)

    const byOldestPage2 = await listListings({ sort: 'oldest', page: 2, limit: 2 })
    expect(byOldestPage2.items.map((i) => i.id)).toEqual([3])
    expect(byOldestPage2.has_more).toBe(false)

    await expect(
      listListings({ minPriceCents: 5000, maxPriceCents: 1000 }),
    ).rejects.toMatchObject({ code: 'INVALID_PAYLOAD', status: 422 })
  })

  it('enforces ownership on edit, status change, image attachment, and delete', async () => {
    const file = new File(['png'], 'item.png', { type: 'image/png' })
    const media = await uploadListingImage(file)

    const created = await createListing({
      title: '  Bike Helmet  ',
      description: '  Size M, clean  ',
      priceCents: 2500,
      currency: 'EUR',
      category: 'sports',
      condition: 'like_new',
      location: '  Campus  ',
      mediaIds: [media.id],
    })
    expect(created.title).toBe('Bike Helmet')
    expect(created.location).toBe('Campus')
    expect(created.is_mine).toBe(true)
    expect(created.media).toHaveLength(1)

    const updated = await updateListingStatus(created.id, 'RESERVED')
    expect(updated.status).toBe('RESERVED')

    // Switch to bob (non-owner)
    useAuthStore.setState({ status: 'authenticated', user: bob })

    const viewedByBob = await getListing(created.id)
    expect(viewedByBob.is_mine).toBe(false)

    await expect(
      createListing({
        title: 'Stolen',
        description: 'Using alice media',
        priceCents: 100,
        currency: 'EUR',
        category: 'other',
        condition: 'fair',
        mediaIds: [media.id],
      }),
    ).rejects.toBeInstanceOf(ApiError)

    await expect(updateListing(created.id, { priceCents: 100 })).rejects.toMatchObject({
      code: 'FORBIDDEN',
      status: 403,
    })
    await expect(deleteListing(created.id)).rejects.toMatchObject({
      code: 'FORBIDDEN',
      status: 403,
    })

    // Switch to moderator: allowed to delete
    useAuthStore.setState({ status: 'authenticated', user: moderator })
    await deleteListing(created.id)
    await expect(getListing(created.id)).rejects.toMatchObject({
      code: 'NOT_FOUND',
      status: 404,
    })
  })
})
