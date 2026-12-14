import { useEffect, useState, type FormEvent } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { ListingBadges, SelectField } from '@/components/marketplace/MarketplaceShared'
import { Alert, Avatar, Button, Card, CardContent, EmptyState, Input, Spinner, Tabs } from '@/components/ui'
import { errorMessage, marketplaceClient } from '@/lib/marketplace'
import { useAuthStore } from '@/stores/auth'
import {
  CATEGORY_LABELS,
  CATEGORY_OPTIONS,
  CONDITION_LABELS,
  CONDITION_OPTIONS,
  SORT_LABELS,
  SORT_OPTIONS,
  STATUS_LABELS,
  STATUS_OPTIONS,
  formatListingPrice,
  parsePriceToCents,
  type Listing,
  type ListingCategory,
  type ListingCondition,
  type ListingSort,
  type ListingStatus,
} from '@/types/marketplace'

const PAGE_LIMIT = 12

const readEnum = <T extends string>(raw: string | null, map: Record<T, string>): T | '' =>
  raw && raw in map ? (raw as T) : ''

export default function MarketplacePage() {
  const currentUsername = useAuthStore((state) => state.user?.username)
  const [searchParams, setSearchParams] = useSearchParams()

  const scope: 'all' | 'mine' = searchParams.get('scope') === 'mine' ? 'mine' : 'all'
  const q = searchParams.get('q') ?? ''
  const category = readEnum<ListingCategory>(searchParams.get('category'), CATEGORY_LABELS)
  const condition = readEnum<ListingCondition>(searchParams.get('condition'), CONDITION_LABELS)
  const status = readEnum<ListingStatus>(searchParams.get('status'), STATUS_LABELS)
  const sort: ListingSort = readEnum<ListingSort>(searchParams.get('sort'), SORT_LABELS) || 'newest'
  const rawPage = Number(searchParams.get('page'))
  const page = Number.isInteger(rawPage) && rawPage >= 1 ? rawPage : 1
  const minParam = searchParams.get('min_price') ?? ''
  const maxParam = searchParams.get('max_price') ?? ''
  const minPriceCents = minParam ? (parsePriceToCents(minParam) ?? undefined) : undefined
  const maxPriceCents = maxParam ? (parsePriceToCents(maxParam) ?? undefined) : undefined

  const [priceError, setPriceError] = useState('')
  const [data, setData] = useState<{ items: Listing[]; total: number; hasMore: boolean }>({
    items: [],
    total: 0,
    hasMore: false,
  })
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState('')

  useEffect(() => {
    const controller = new AbortController()
    setLoading(true)
    setLoadError('')
    void marketplaceClient
      .list(
        {
          q: q || undefined,
          category: category || undefined,
          condition: condition || undefined,
          status: status || undefined,
          sellerUsername: scope === 'mine' ? currentUsername : undefined,
          minPriceCents,
          maxPriceCents,
          sort,
          page,
          limit: PAGE_LIMIT,
        },
        { signal: controller.signal },
      )
      .then((res) => !controller.signal.aborted && setData({ items: res.items, total: res.total, hasMore: res.hasMore }))
      .catch((err: unknown) => {
        if (!controller.signal.aborted) {
          setLoadError(errorMessage(err, 'Could not load marketplace listings. Try refreshing.'))
        }
      })
      .finally(() => !controller.signal.aborted && setLoading(false))
    return () => controller.abort()
  }, [q, category, condition, status, scope, currentUsername, minPriceCents, maxPriceCents, sort, page])

  function updateParams(patch: Record<string, string | null>, resetPage = true) {
    const next = new URLSearchParams(searchParams)
    for (const [k, v] of Object.entries(patch)) {
      if (v) next.set(k, v)
      else next.delete(k)
    }
    if (resetPage) next.delete('page')
    setSearchParams(next)
  }

  function applyFilters(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setPriceError('')
    const fd = new FormData(event.currentTarget)
    const rawQ = String(fd.get('q') ?? '').trim()
    const rawMin = String(fd.get('min_price') ?? '').trim()
    const rawMax = String(fd.get('max_price') ?? '').trim()
    const parsedMin = rawMin ? parsePriceToCents(rawMin) : undefined
    if (parsedMin === null) return setPriceError('Enter a valid minimum price (e.g. 10 or 12.50).')
    const parsedMax = rawMax ? parsePriceToCents(rawMax) : undefined
    if (parsedMax === null) return setPriceError('Enter a valid maximum price (e.g. 100 or 99.99).')
    if (parsedMin !== undefined && parsedMax !== undefined && parsedMin > parsedMax) {
      return setPriceError('Minimum price cannot exceed maximum price.')
    }
    updateParams({ q: rawQ || null, min_price: rawMin || null, max_price: rawMax || null })
  }

  function clearFilters() {
    setPriceError('')
    setSearchParams(scope === 'mine' ? { scope: 'mine' } : {})
  }

  const hasActiveFilters = Boolean(q || category || condition || status || minParam || maxParam || sort !== 'newest')
  const totalPages = Math.max(1, Math.ceil(data.total / PAGE_LIMIT))

  return (
    <div className="flex flex-col gap-6">
      <section className="relative overflow-hidden rounded-lg bg-aurora px-6 py-8 text-white shadow-soft sm:px-10 sm:py-10">
        <div className="relative flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
          <div className="max-w-xl">
            <p className="text-sm font-medium uppercase tracking-wider text-white/80">Marketplace</p>
            <h1 className="mt-1 font-display text-3xl font-bold tracking-tight sm:text-4xl">
              Buy and sell second-hand gear locally.
            </h1>
            <p className="mt-2 text-white/90">
              Browse community listings, filter by category or price, and contact sellers directly.
            </p>
          </div>
          <Link
            to="/marketplace/new"
            className="inline-flex h-11 shrink-0 items-center justify-center rounded-full bg-white px-5 text-sm font-semibold text-brand shadow-soft transition-colors hover:bg-white/90"
          >
            + Sell an item
          </Link>
        </div>
      </section>

      <Tabs
        label="Marketplace views"
        value={scope}
        onChange={(next) => updateParams({ scope: next === 'mine' ? 'mine' : null })}
        items={[
          { value: 'all', label: 'All listings' },
          { value: 'mine', label: 'My listings' },
        ]}
      />

      <Card className="p-4 sm:p-5">
        <form key={`${q}|${minParam}|${maxParam}`} onSubmit={applyFilters} className="space-y-4">
          <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-4">
            <Input name="q" label="Search" placeholder="Keyboard, books, desk..." defaultValue={q} />
            <SelectField
              label="Category"
              value={category}
              options={CATEGORY_OPTIONS}
              emptyLabel="All categories"
              onChange={(v) => updateParams({ category: v || null })}
            />
            <SelectField
              label="Condition"
              value={condition}
              options={CONDITION_OPTIONS}
              emptyLabel="Any condition"
              onChange={(v) => updateParams({ condition: v || null })}
            />
            <SelectField
              label="Status"
              value={status}
              options={STATUS_OPTIONS}
              emptyLabel="All statuses"
              onChange={(v) => updateParams({ status: v || null })}
            />
          </div>

          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Input name="min_price" label="Min price" inputMode="decimal" placeholder="0.00" defaultValue={minParam} />
            <Input name="max_price" label="Max price" inputMode="decimal" placeholder="500.00" defaultValue={maxParam} />
            <SelectField
              label="Sort by"
              value={sort}
              options={SORT_OPTIONS}
              onChange={(v) => updateParams({ sort: v === 'newest' ? null : v || null })}
            />
            <div className="flex items-end gap-2">
              <Button type="submit" className="flex-1">Apply</Button>
              {hasActiveFilters ? (
                <Button type="button" variant="secondary" onClick={clearFilters}>Reset</Button>
              ) : null}
            </div>
          </div>

          {priceError ? <Alert tone="danger">{priceError}</Alert> : null}
        </form>
      </Card>

      {loadError ? <Alert tone="danger">{loadError}</Alert> : null}

      {loading ? (
        <div className="flex justify-center py-12">
          <Spinner size="lg" label="Loading marketplace listings" />
        </div>
      ) : data.items.length === 0 ? (
        <EmptyState
          title={scope === 'mine' ? 'You have no listings yet' : 'No listings found'}
          description={
            hasActiveFilters
              ? 'Try adjusting or resetting your filters.'
              : 'Be the first to post an item for the community.'
          }
          action={
            hasActiveFilters ? (
              <Button variant="secondary" onClick={clearFilters}>Reset filters</Button>
            ) : (
              <Link
                to="/marketplace/new"
                className="inline-flex h-10 items-center justify-center rounded-full bg-brand px-4 text-sm font-semibold text-white hover:bg-brand-strong"
              >
                Create a listing
              </Link>
            )
          }
        />
      ) : (
        <>
          <div className="flex items-center justify-between text-sm text-ink-muted">
            <p>Showing {data.items.length} of {data.total} {data.total === 1 ? 'listing' : 'listings'}</p>
            <p>Page {page} of {totalPages}</p>
          </div>

          <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
            {data.items.map((item) => (
              <Card key={item.id} className="flex flex-col overflow-hidden transition-shadow hover:shadow-md">
                <Link to={`/marketplace/${item.id}`} className="block aspect-[4/3] w-full overflow-hidden bg-surface-muted">
                  {item.media[0] ? (
                    <img src={item.media[0].url} alt={item.title} loading="lazy" className="h-full w-full object-cover" />
                  ) : (
                    <div className="flex h-full w-full items-center justify-center text-sm font-medium text-ink-muted">
                      No photo
                    </div>
                  )}
                </Link>

                <CardContent className="flex flex-1 flex-col gap-3 p-4">
                  <div className="flex items-start justify-between gap-2">
                    <Link to={`/marketplace/${item.id}`} className="line-clamp-2 font-display text-base font-semibold text-ink hover:text-brand">
                      {item.title}
                    </Link>
                    <span className="shrink-0 font-display text-base font-bold text-brand">
                      {formatListingPrice(item.priceCents, item.currency)}
                    </span>
                  </div>

                  <ListingBadges listing={item} />
                  <p className="line-clamp-2 text-sm text-ink-muted">{item.description}</p>

                  <div className="mt-auto flex items-center justify-between border-t border-line pt-3 text-xs text-ink-muted">
                    <Link
                      to={`/profile/${encodeURIComponent(item.sellerUsername)}`}
                      className="flex items-center gap-2 font-medium text-ink hover:text-brand"
                    >
                      <Avatar name={item.sellerUsername} src={item.sellerAvatarUrl ?? undefined} size="sm" />
                      <span>{item.sellerUsername}</span>
                    </Link>
                    {item.location ? <span className="truncate pl-2">{item.location}</span> : null}
                  </div>
                </CardContent>
              </Card>
            ))}
          </div>

          {totalPages > 1 ? (
            <nav aria-label="Marketplace pagination" className="flex items-center justify-between pt-2">
              <Button
                type="button"
                variant="secondary"
                disabled={page <= 1}
                onClick={() => updateParams({ page: page > 2 ? String(page - 1) : null }, false)}
              >
                Previous
              </Button>
              <span className="text-sm text-ink-muted">Page {page} of {totalPages}</span>
              <Button
                type="button"
                variant="secondary"
                disabled={!data.hasMore}
                onClick={() => updateParams({ page: String(page + 1) }, false)}
              >
                Next
              </Button>
            </nav>
          ) : null}
        </>
      )}
    </div>
  )
}
