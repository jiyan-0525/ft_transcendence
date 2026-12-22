import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import {
  getCommunity,
  joinCommunity,
  leaveCommunity,
  listCommunityMembers,
} from '@/lib/communities'
import type { Community, CommunityMember } from '@/types/communities'
import { Button, Card, CardContent, CardHeader, CardTitle, EmptyState } from '@/components/ui'

export default function CommunityDetailPage() {
  const { slug = '' } = useParams<{ slug: string }>()
  const [community, setCommunity] = useState<Community | null>(null)
  const [members, setMembers] = useState<CommunityMember[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [actionError, setActionError] = useState('')

  useEffect(() => {
    if (!slug) {
      setLoading(false)
      setError('Community not found.')
      return
    }
    let active = true
    setLoading(true)
    setError('')

    Promise.all([getCommunity(slug), listCommunityMembers(slug)])
      .then(([detail, memberPage]) => {
        if (!active) return
        setCommunity(detail)
        setMembers(memberPage.items)
      })
      .catch(() => {
        if (active) setError('Could not load community.')
      })
      .finally(() => {
        if (active) setLoading(false)
      })

    return () => {
      active = false
    }
  }, [slug])

  async function toggleMembership() {
    if (!community || busy || community.viewer_role === 'OWNER') return
    setBusy(true)
    setActionError('')
    try {
      if (community.viewer_role === 'MEMBER') {
        await leaveCommunity(community.slug)
      } else {
        await joinCommunity(community.slug)
      }
      const [detail, memberPage] = await Promise.all([
        getCommunity(community.slug),
        listCommunityMembers(community.slug),
      ])
      setCommunity(detail)
      setMembers(memberPage.items)
    } catch {
      setActionError('Could not update community membership. Please try again.')
    } finally {
      setBusy(false)
    }
  }

  if (loading) return <p className="text-sm text-ink-muted">Loading community...</p>
  if (error || !community) {
    return (
      <div className="space-y-4">
        <p role="alert" className="text-sm text-danger">
          {error || 'Community not found.'}
        </p>
        <Link to="/communities" className="text-sm font-medium text-brand hover:underline">
          Back to communities
        </Link>
      </div>
    )
  }

  const isOwner = community.viewer_role === 'OWNER'
  const isJoined = community.viewer_role === 'MEMBER' || isOwner

  return (
    <div className="space-y-6">
      <Link to="/communities" className="text-sm font-medium text-brand hover:underline">
        ← Back to communities
      </Link>

      <Card>
        <CardHeader className="flex flex-row items-start justify-between gap-4">
          <div className="space-y-1">
            <CardTitle className="text-2xl">{community.name}</CardTitle>
            <p className="text-xs text-ink-muted">
              {community.member_count} {community.member_count === 1 ? 'member' : 'members'} · Owner: {community.owner_username}
            </p>
          </div>
          <Button
            type="button"
            variant="secondary"
            size="sm"
            disabled={isOwner || busy}
            aria-pressed={isJoined}
            onClick={() => void toggleMembership()}
          >
            {isOwner ? 'Owner' : isJoined ? 'Joined' : 'Join'}
          </Button>
        </CardHeader>
        <CardContent>
          <p className="text-sm text-ink-muted">{community.description}</p>
          {actionError && (
            <p role="alert" className="mt-3 text-sm text-danger">
              {actionError}
            </p>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Members</CardTitle>
        </CardHeader>
        <CardContent>
          {members.length === 0 ? (
            <EmptyState title="No members yet" description="Be the first to join this community." />
          ) : (
            <ul className="divide-y divide-line">
              {members.map((member) => (
                <li key={member.user_id} className="flex items-center justify-between py-2.5 text-sm">
                  <Link
                    to={`/profile/${encodeURIComponent(member.username)}`}
                    className="font-medium text-ink hover:text-brand"
                  >
                    {member.username}
                  </Link>
                  <span className="text-xs text-ink-muted">{member.role}</span>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
