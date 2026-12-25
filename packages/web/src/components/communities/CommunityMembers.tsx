import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  getCommunity,
  listCommunityMembers,
  removeCommunityMember,
  transferOwnership,
} from '@/lib/communities'
import { communityErrorMessage } from '@/lib/communityErrors'
import type { Community, CommunityMember } from '@/types/communities'
import { Avatar, Button, Card, CardContent, CardHeader, CardTitle, EmptyState } from '@/components/ui'

const PAGE_SIZE = 20

type Props = {
  community: Community
  /** Called with the fresh community after a removal or an ownership transfer. */
  onCommunityChange: (community: Community) => void
}

/**
 * Members-only roster (contract §2). The owner can remove a member or make
 * them the new owner; the server re-checks both.
 */
export function CommunityMembers({ community, onCommunityChange }: Props) {
  const isMember = community.viewer_role !== null
  const isOwner = community.viewer_role === 'OWNER'

  const [members, setMembers] = useState<CommunityMember[]>([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [hasMore, setHasMore] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [busyUser, setBusyUser] = useState<number | null>(null)

  useEffect(() => {
    if (!isMember) return
    let active = true
    setLoading(true)
    setError('')
    listCommunityMembers(community.slug, { page, limit: PAGE_SIZE })
      .then((result) => {
        if (!active) return
        setMembers((current) => {
          if (page === 1) return result.items
          const seen = new Set(current.map((member) => member.user_id))
          return [...current, ...result.items.filter((member) => !seen.has(member.user_id))]
        })
        setTotal(result.total)
        setHasMore(result.has_more)
      })
      .catch((caught: unknown) => {
        if (active) setError(communityErrorMessage(caught, 'Could not load members.'))
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [community.slug, isMember, page])

  async function removeMember(member: CommunityMember) {
    if (busyUser !== null) return
    if (!window.confirm(`Remove ${member.username} from ${community.name}? They will not be able to rejoin.`)) return
    setBusyUser(member.user_id)
    setError('')
    try {
      await removeCommunityMember(community.slug, member.user_id)
      setMembers((current) => current.filter((item) => item.user_id !== member.user_id))
      setTotal((current) => Math.max(0, current - 1))
      onCommunityChange(await getCommunity(community.slug))
    } catch (caught) {
      setError(communityErrorMessage(caught, 'Could not remove the member.'))
    } finally {
      setBusyUser(null)
    }
  }

  async function makeOwner(member: CommunityMember) {
    if (busyUser !== null) return
    if (!window.confirm(`Make ${member.username} the owner of ${community.name}? You will become a regular member.`)) return
    setBusyUser(member.user_id)
    setError('')
    try {
      onCommunityChange(await transferOwnership(community.slug, member.user_id))
    } catch (caught) {
      setError(communityErrorMessage(caught, 'Could not transfer ownership.'))
      setBusyUser(null)
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Members{isMember && total > 0 ? ` (${total})` : ''}</CardTitle>
      </CardHeader>
      <CardContent className="space-y-3">
        {!isMember ? (
          <EmptyState title="Join to see members" description="Join this community to view its members list." />
        ) : (
          <>
            {error && (
              <p role="alert" className="text-sm text-danger">
                {error}
              </p>
            )}
            {!loading && !error && members.length === 0 && (
              <EmptyState title="No members yet" description="Be the first to join this community." />
            )}
            <ul className="divide-y divide-line">
              {members.map((member) => (
                <li key={member.user_id} className="flex flex-wrap items-center justify-between gap-2 py-2.5 text-sm">
                  <Link
                    to={`/profile/${encodeURIComponent(member.username)}`}
                    className="flex items-center gap-2 font-medium text-ink hover:text-brand"
                  >
                    <Avatar name={member.username} src={member.avatar_url ?? undefined} size="sm" />
                    {member.username}
                  </Link>
                  <div className="flex items-center gap-2">
                    <span className="text-xs text-ink-muted">{member.role}</span>
                    {isOwner && member.role === 'MEMBER' && (
                      <>
                        <Button
                          type="button"
                          variant="secondary"
                          size="sm"
                          disabled={busyUser !== null}
                          onClick={() => void makeOwner(member)}
                        >
                          Make owner
                        </Button>
                        <Button
                          type="button"
                          variant="ghost"
                          size="sm"
                          disabled={busyUser !== null}
                          onClick={() => void removeMember(member)}
                        >
                          Remove
                        </Button>
                      </>
                    )}
                  </div>
                </li>
              ))}
            </ul>
            {loading && (
              <p role="status" className="text-sm text-ink-muted">
                Loading members…
              </p>
            )}
            {hasMore && !loading && (
              <Button type="button" variant="secondary" onClick={() => setPage((current) => current + 1)}>
                Load more members
              </Button>
            )}
          </>
        )}
      </CardContent>
    </Card>
  )
}
