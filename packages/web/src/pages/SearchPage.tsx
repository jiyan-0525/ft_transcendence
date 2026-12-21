import { FormEvent, useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { api } from '@/lib/api'

type SearchType = 'all' | 'users' | 'posts' | 'articles' | 'events' | 'listings'
type SearchSort = 'recent' | 'oldest'

interface SearchResultItem {
  type: 'user' | 'post' | 'article' | 'event' | 'listing'
  id: number
  title: string
  snippet: string
  author_username: string | null
  url: string
  created_at: string
  meta: Record<string, unknown>
}

interface SearchResponse {
  items: SearchResultItem[]
  total: number
  limit: number
  offset: number
  has_more: boolean
}

const TYPE_OPTIONS: { value: SearchType; label: string }[] = [
  { value: 'all', label: 'All' },
  { value: 'users', label: 'Users' },
  { value: 'posts', label: 'Posts' },
  { value: 'articles', label: 'Articles' },
  { value: 'events', label: 'Events' },
  { value: 'listings', label: 'Marketplace' },
]

const LISTING_CATEGORIES = [
  'electronics',
  'books',
  'furniture',
  'clothing',
  'sports',
  'musical_instruments',
  'other',
]
const LISTING_STATUSES = ['AVAILABLE', 'RESERVED', 'SOLD']
const EVENT_STATUSES = ['SCHEDULED', 'CANCELLED']

const PAGE_SIZE = 20

const TYPE_BADGE: Record<SearchResultItem['type'], string> = {
  user: 'User',
  post: 'Post',
  article: 'Article',
  event: 'Event',
  listing: 'Listing',
}

export default function SearchPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const q = searchParams.get('q') ?? ''
  const rawType = (searchParams.get('type') ?? 'all') as SearchType
  const type: SearchType = TYPE_OPTIONS.some((o) => o.value === rawType) ? rawType : 'all'
  const sort: SearchSort = searchParams.get('sort') === 'oldest' ? 'oldest' : 'recent'
  const category = searchParams.get('category') ?? ''
  const status = searchParams.get('status') ?? ''
  const offset = Math.max(0, Number.parseInt(searchParams.get('offset') ?? '0', 10) || 0)

  const [input, setInput] = useState(q)
  const [data, setData] = useState<SearchResponse | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    setInput(q)
  }, [q])

  useEffect(() => {
    let cancelled = false
    async function load() {
      setLoading(true)
      setError(null)
      try {
        const params = new URLSearchParams()
        if (q.trim()) params.set('q', q.trim())
        params.set('type', type)
        params.set('sort', sort)
        if (type === 'listings' && category) params.set('category', category)
        if ((type === 'listings' || type === 'events') && status) params.set('status', status)
        params.set('limit', String(PAGE_SIZE))
        params.set('offset', String(offset))
        const res = await api.get<SearchResponse>(`/search?${params.toString()}`)
        if (!cancelled) setData(res)
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : 'Failed to load search results.')
        }
      } finally {
        if (!cancelled) setLoading(false)
      }
    }
    void load()
    return () => {
      cancelled = true
    }
  }, [q, type, sort, category, status, offset])

  function updateParams(
    next: Partial<{ q: string; type: SearchType; sort: SearchSort; category: string; status: string; offset: number }>,
  ) {
    const params = new URLSearchParams(searchParams)
    if (next.q !== undefined) {
      if (next.q.trim()) params.set('q', next.q.trim())
      else params.delete('q')
    }
    if (next.type !== undefined) {
      params.set('type', next.type)
      if (next.type !== 'listings') params.delete('category')
      if (next.type !== 'listings' && next.type !== 'events') params.delete('status')
    }
    if (next.sort !== undefined) params.set('sort', next.sort)
    if (next.category !== undefined) {
      if (next.category) params.set('category', next.category)
      else params.delete('category')
    }
    if (next.status !== undefined) {
      if (next.status) params.set('status', next.status)
      else params.delete('status')
    }
    if (next.offset !== undefined) {
      if (next.offset > 0) params.set('offset', String(next.offset))
      else params.delete('offset')
    }
    setSearchParams(params)
  }

  function handleSubmit(e: FormEvent) {
    e.preventDefault()
    updateParams({ q: input, offset: 0 })
  }

  return (
    <div className="mx-auto max-w-3xl space-y-6 px-4 py-6">
      <div className="space-y-1">
        <h1 className="text-2xl font-bold">Search</h1>
        <p className="text-sm text-gray-500">
          Search users, friends&apos; posts, published articles, events, and marketplace listings.
        </p>
      </div>

      <form onSubmit={handleSubmit} className="flex gap-2">
        <input
          type="search"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Search keywords..."
          aria-label="Search keywords"
          className="flex-1 rounded-md border border-gray-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
        />
        <button
          type="submit"
          className="rounded-md bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700"
        >
          Search
        </button>
      </form>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap gap-2" role="tablist" aria-label="Filter by type">
          {TYPE_OPTIONS.map((opt) => (
            <button
              key={opt.value}
              type="button"
              role="tab"
              aria-selected={type === opt.value}
              onClick={() => updateParams({ type: opt.value, offset: 0 })}
              className={`rounded-full px-3 py-1 text-xs font-medium transition ${
                type === opt.value
                  ? 'bg-blue-600 text-white'
                  : 'bg-gray-100 text-gray-700 hover:bg-gray-200'
              }`}
            >
              {opt.label}
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-3">
          {type === 'listings' && (
            <label className="flex items-center gap-2 text-xs text-gray-600">
              Category
              <select
                value={category}
                onChange={(e) => updateParams({ category: e.target.value, offset: 0 })}
                aria-label="Filter by category"
                className="rounded border border-gray-300 px-2 py-1 text-xs"
              >
                <option value="">All</option>
                {LISTING_CATEGORIES.map((c) => (
                  <option key={c} value={c}>
                    {c.replace(/_/g, ' ')}
                  </option>
                ))}
              </select>
            </label>
          )}

          {(type === 'listings' || type === 'events') && (
            <label className="flex items-center gap-2 text-xs text-gray-600">
              Status
              <select
                value={status}
                onChange={(e) => updateParams({ status: e.target.value, offset: 0 })}
                aria-label="Filter by status"
                className="rounded border border-gray-300 px-2 py-1 text-xs"
              >
                <option value="">All</option>
                {(type === 'listings' ? LISTING_STATUSES : EVENT_STATUSES).map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>
            </label>
          )}

          <label className="flex items-center gap-2 text-xs text-gray-600">
            Sort
            <select
              value={sort}
              onChange={(e) => updateParams({ sort: e.target.value as SearchSort, offset: 0 })}
              aria-label="Sort results"
              className="rounded border border-gray-300 px-2 py-1 text-xs"
            >
              <option value="recent">Newest first</option>
              <option value="oldest">Oldest first</option>
            </select>
          </label>
        </div>
      </div>

      {error && (
        <div role="alert" className="rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-700">
          {error}
        </div>
      )}

      {loading && <p className="text-sm text-gray-500">Searching...</p>}

      {!loading && !error && data && (
        <div className="space-y-4">
          <p className="text-xs text-gray-500">
            {data.total} {data.total === 1 ? 'result' : 'results'}
            {q.trim() ? ` for "${q.trim()}"` : ''}
          </p>

          {data.items.length === 0 ? (
            <div className="rounded-md border border-dashed border-gray-300 p-8 text-center text-sm text-gray-500">
              No matching results found.
            </div>
          ) : (
            <ul className="space-y-3">
              {data.items.map((item) => (
                <li
                  key={`${item.type}-${item.id}`}
                  className="rounded-lg border border-gray-200 bg-white p-4 shadow-sm"
                >
                  <div className="flex items-center justify-between gap-2">
                    <Link to={item.url} className="font-medium text-blue-700 hover:underline">
                      {item.title}
                    </Link>
                    <span className="rounded bg-gray-100 px-2 py-0.5 text-xs font-medium text-gray-600">
                      {TYPE_BADGE[item.type]}
                    </span>
                  </div>
                  {item.snippet && (
                    <p className="mt-1 text-sm text-gray-600">{item.snippet}</p>
                  )}
                  <div className="mt-2 flex flex-wrap gap-3 text-xs text-gray-400">
                    {item.author_username && <span>@{item.author_username}</span>}
                    <span>{new Date(item.created_at).toLocaleDateString()}</span>
                    {typeof item.meta.price_cents === 'number' && (
                      <span>
                        {(item.meta.price_cents / 100).toFixed(2)}{' '}
                        {String(item.meta.currency ?? 'EUR')}
                      </span>
                    )}
                    {typeof item.meta.location === 'string' && item.meta.location && (
                      <span>{item.meta.location}</span>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          )}

          {(offset > 0 || data.has_more) && (
            <div className="flex items-center justify-between pt-2">
              <button
                type="button"
                disabled={offset === 0}
                onClick={() => updateParams({ offset: Math.max(0, offset - PAGE_SIZE) })}
                className="rounded border border-gray-300 px-3 py-1 text-xs disabled:opacity-40"
              >
                Previous
              </button>
              <button
                type="button"
                disabled={!data.has_more}
                onClick={() => updateParams({ offset: offset + PAGE_SIZE })}
                className="rounded border border-gray-300 px-3 py-1 text-xs disabled:opacity-40"
              >
                Next
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
