import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { getCommunity, joinCommunity, leaveCommunity } from '@/lib/communities'
import { communityErrorMessage } from '@/lib/communityErrors'
import type { Community } from '@/types/communities'
import { Button, Card, CardContent, CardHeader, CardTitle } from '@/components/ui'
import { CommunityMembers } from '@/components/communities/CommunityMembers'
import { CommunityOwnerPanel } from '@/components/communities/CommunityOwnerPanel'
import { CommunityPosts } from '@/components/communities/CommunityPosts'
import { useAuthStore } from '@/stores/auth'

export default function CommunityDetailPage() {
  const { slug = '' } = useParams<{ slug: string }>()
  const navigate = useNavigate()
  const currentUser = useAuthStore((state) => state.user)
  const [community, setCommunity] = useState<Community | null>(null)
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

    getCommunity(slug)
      .then((detail) => {
        if (active) setCommunity(detail)
      })
      .catch((caught: unknown) => {
        if (active) setError(communityErrorMessage(caught, 'Could not load community.'))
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
      setCommunity(await getCommunity(community.slug))
    } catch (caught) {
      setActionError(communityErrorMessage(caught, 'Could not update community membership. Please try again.'))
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

      {isOwner && (
        <CommunityOwnerPanel
          community={community}
          onUpdated={setCommunity}
          onArchived={() => navigate('/communities', { replace: true })}
        />
      )}

      <CommunityPosts
        key={`${community.slug}-${community.viewer_role ?? 'none'}`}
        community={community}
        currentUsername={currentUser?.username}
        currentRole={currentUser?.role}
      />

      <CommunityMembers
        key={`${community.slug}-${community.viewer_role ?? 'none'}-${community.owner_id}`}
        community={community}
        onCommunityChange={setCommunity}
      />
    </div>
  )
}
