import { useEffect, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { createCommunity, getCommunity, joinCommunity, leaveCommunity, listCommunities } from '@/lib/communities'
import { communityErrorMessage } from '@/lib/communityErrors'
import type { Community, CommunityScope, CommunitySort } from '@/types/communities'
import { Button, Card, CardContent, CardHeader, CardTitle, EmptyState, Input, Textarea } from '@/components/ui'
const PAGE_SIZE = 20

const SCOPES: { value: CommunityScope; label: string }[] = [
  { value: 'all', label: 'All communities' },
  { value: 'joined', label: 'Joined by me' },
  { value: 'owned', label: 'Owned by me' },
]

export default function CommunitiesPage() {
  const [communities, setCommunities] = useState<Community[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [busySlug, setBusySlug] = useState<string | null>(null)
  const [actionError, setActionError] = useState('')
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [creating, setCreating] = useState(false)
  const [createError, setCreateError] = useState('')
  const [query, setQuery] = useState('')
  const [search, setSearch] = useState('')
  const [scope, setScope] = useState<CommunityScope>('all')
  const [sort, setSort] = useState<CommunitySort>('newest')
  const [page, setPage] = useState(1)
  const [hasMore, setHasMore] = useState(false)
  const [total, setTotal] = useState(0)
  const [reloadKey, setReloadKey] = useState(0)

  useEffect(() => {
    let active = true
    setLoading(true)
    setError('')

    listCommunities({ q: search || undefined, scope, sort, page, limit: PAGE_SIZE })
      .then((result) => {
        if (!active) return
        setCommunities((current) => {
          if (page === 1) return result.items
          const seen = new Set(current.map((item) => item.id))
          return [...current, ...result.items.filter((item) => !seen.has(item.id))]
        })
        setTotal(result.total)
        setHasMore(result.has_more)
      })
      .catch((caught: unknown) => {
        if (active) setError(communityErrorMessage(caught, 'Could not load communities.'))
      })
      .finally(() => {
        if (active) setLoading(false)
      })

    return () => {
      active = false
    }
  }, [search, scope, sort, page, reloadKey])

  async function toggleMembership(community: Community) {
    if (busySlug !== null || community.viewer_role === 'OWNER') return
    setBusySlug(community.slug)
    setActionError('')
    try {
      let updated: Community
      if (community.viewer_role === 'MEMBER') {
        await leaveCommunity(community.slug)
        updated = await getCommunity(community.slug)
      } else {
        updated = await joinCommunity(community.slug)
      }
      setCommunities((current) =>
        scope === 'joined' && updated.viewer_role === null
          ? current.filter((item) => item.id !== updated.id)
          : current.map((item) => (item.id === updated.id ? updated : item)),
      )
    } catch (caught) {
      setActionError(communityErrorMessage(caught, 'Could not update community membership. Please try again.'))
    } finally {
      setBusySlug(null)
    }
  }

  function applySearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setSearch(query.trim())
    setPage(1)
  }

  function clearSearch() {
    setQuery('')
    setSearch('')
    setPage(1)
  }

  function changeScope(next: CommunityScope) {
    setScope(next)
    setPage(1)
  }

  function changeSort(next: CommunitySort) {
    setSort(next)
    setPage(1)
  }

  async function handleCreate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const trimmedName = name.trim()
    if (!trimmedName || creating) return
    setCreating(true)
    setCreateError('')
    try {
      await createCommunity({ name: trimmedName, description: description.trim() })
      setName('')
      setDescription('')
      setPage(1)
      setReloadKey((current) => current + 1)
    } catch (caught) {
      setCreateError(communityErrorMessage(caught, 'Could not create community. Please try again.'))
    } finally {
      setCreating(false)
    }
  }

  const emptyTitle = search
    ? 'No matching communities'
    : scope === 'joined'
      ? "You haven't joined any communities yet"
      : scope === 'owned'
        ? "You don't own any communities yet"
        : 'No communities yet'
  const emptyDescription = search
    ? 'Try another name or community ID.'
    : scope === 'all'
      ? 'Create the first community.'
      : 'Browse all communities to find one.'

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold text-ink">Communities</h1>

      <Card>
        <CardHeader>
          <CardTitle>Create a community</CardTitle>
        </CardHeader>
        <CardContent>
          <form onSubmit={(e) => void handleCreate(e)} className="space-y-3">
            <Input
              label="Community name"
              placeholder="Community name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              required
            />
            <Textarea
              label="Community description"
              placeholder="What is this community about?"
              rows={2}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
            />
            {createError && (
              <p role="alert" className="text-sm text-danger">
                {createError}
              </p>
            )}
            <Button type="submit" disabled={creating || !name.trim()}>
              {creating ? 'Creating...' : 'Create community'}
            </Button>
          </form>
        </CardContent>
      </Card>

      <Card>
        <CardContent className="space-y-3 pt-4">
          <form role="search" onSubmit={applySearch} className="flex flex-wrap items-end gap-3">
            <div className="min-w-[14rem] flex-1">
              <Input
                label="Search communities"
                placeholder="Name or community ID"
                value={query}
                maxLength={120}
                onChange={(e) => setQuery(e.target.value)}
              />
            </div>
            <Button type="submit" variant="secondary">
              Search
            </Button>
            {search && (
              <Button type="button" variant="ghost" onClick={clearSearch}>
                Clear
              </Button>
            )}
          </form>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap gap-2" role="group" aria-label="Show communities">
              {SCOPES.map((option) => (
                <Button
                  key={option.value}
                  type="button"
                  size="sm"
                  variant={scope === option.value ? 'primary' : 'secondary'}
                  aria-pressed={scope === option.value}
                  onClick={() => changeScope(option.value)}
                >
                  {option.label}
                </Button>
              ))}
            </div>
            <label className="flex items-center gap-2 text-sm text-ink-muted">
              Sort by
              <select
                value={sort}
                onChange={(e) => changeSort(e.target.value as CommunitySort)}
                className="rounded-md border border-line bg-surface px-2 py-1 text-sm text-ink"
              >
                <option value="newest">Newest</option>
                <option value="name">Name</option>
              </select>
            </label>
          </div>
          {!loading && !error && (
            <p className="text-xs text-ink-muted">
              {total} {total === 1 ? 'community' : 'communities'}
              {search ? ` matching “${search}”` : ''}
            </p>
          )}
        </CardContent>
      </Card>

      {actionError && (
        <p role="alert" className="text-sm text-danger">
          {actionError}
        </p>
      )}

      {error && (
        <p role="alert" className="text-sm text-danger">
          {error}
        </p>
      )}

      {!loading && !error && communities.length === 0 ? (
        <EmptyState title={emptyTitle} description={emptyDescription} />
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {communities.map((community) => {
            const isOwner = community.viewer_role === 'OWNER'
            const isJoined = community.viewer_role === 'MEMBER' || isOwner
            return (
              <Card key={community.id}>
                <CardHeader>
                  <CardTitle>
                    <Link
                      to={`/communities/${encodeURIComponent(community.slug)}`}
                      className="hover:text-brand"
                    >
                      {community.name}
                    </Link>
                  </CardTitle>
                </CardHeader>
                <CardContent className="flex flex-col gap-3">
                  <p className="text-sm text-ink-muted">{community.description}</p>
                  <div className="flex items-center justify-between gap-3">
                    <p className="text-xs text-ink-muted">
                      {community.member_count} {community.member_count === 1 ? 'member' : 'members'}
                    </p>
                    <Button
                      type="button"
                      variant="secondary"
                      size="sm"
                      disabled={isOwner || busySlug === community.slug}
                      aria-pressed={isJoined}
                      onClick={() => void toggleMembership(community)}
                    >
                      {isOwner ? 'Owner' : isJoined ? 'Joined' : 'Join'}
                    </Button>
                  </div>
                </CardContent>
              </Card>
            )
          })}
        </div>
      )}
      {loading && (
        <p role="status" className="text-sm text-ink-muted">
          Loading communities...
        </p>
      )}
      {hasMore && !loading && (
        <Button type="button" variant="secondary" onClick={() => setPage((current) => current + 1)}>
          Load more communities
        </Button>
      )}
    </div>
  )
}
