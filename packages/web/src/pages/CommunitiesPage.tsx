import { useEffect, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { createCommunity, joinCommunity, leaveCommunity, listCommunities } from '@/lib/communities'
import type { Community } from '@/types/communities'
import { Button, Card, CardContent, CardHeader, CardTitle, EmptyState, Input, Textarea } from '@/components/ui'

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

  useEffect(() => {
    let active = true
    setLoading(true)
    setError('')

    listCommunities()
      .then((page) => {
        if (active) setCommunities(page.items)
      })
      .catch(() => {
        if (active) setError('Could not load communities.')
      })
      .finally(() => {
        if (active) setLoading(false)
      })

    return () => {
      active = false
    }
  }, [])

  async function toggleMembership(community: Community) {
    if (busySlug !== null || community.viewer_role === 'OWNER') return
    setBusySlug(community.slug)
    setActionError('')
    try {
      if (community.viewer_role === 'MEMBER') {
        await leaveCommunity(community.slug)
      } else {
        await joinCommunity(community.slug)
      }
      const refreshed = await listCommunities()
      setCommunities(refreshed.items)
    } catch {
      setActionError('Could not update community membership. Please try again.')
    } finally {
      setBusySlug(null)
    }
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
      const refreshed = await listCommunities()
      setCommunities(refreshed.items)
    } catch {
      setCreateError('Could not create community. Please try again.')
    } finally {
      setCreating(false)
    }
  }

  if (loading) return <p className="text-sm text-ink-muted">Loading communities...</p>
  if (error) return <p role="alert" className="text-sm text-danger">{error}</p>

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
              aria-label="Community name"
              placeholder="Community name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              required
            />
            <Textarea
              aria-label="Community description"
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

      {actionError && (
        <p role="alert" className="text-sm text-danger">
          {actionError}
        </p>
      )}

      {communities.length === 0 ? (
        <EmptyState title="No communities yet" description="Create the first community." />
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
    </div>
  )
}
