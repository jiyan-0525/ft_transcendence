import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api } from '@/lib/api'
import { useStartChat } from '@/lib/chat'
import { Alert, Avatar, Button, Card } from '@/components/ui'

export type Profile = {
  id: number; public_id: string; username: string; avatar_url: string | null
  bio: string | null; created_at: string; is_me: boolean
}

export default function ProfilePage() {
  const { username = '' } = useParams()
  return <ProfileView key={username} username={username} />
}

function ProfileView({ username }: { username: string }) {
  const [profile, setProfile] = useState<Profile | null>(null)
  const [error, setError] = useState('')
  const [copyMessage, setCopyMessage] = useState('')
  const [isFriend, setIsFriend] = useState(false)
  const [relationshipError, setRelationshipError] = useState('')
  const [busy, setBusy] = useState(false)
  const chat = useStartChat()
  useEffect(() => {
    const controller = new AbortController()
    setProfile(null)
    setIsFriend(false)
    setRelationshipError('')
    setError('')
    setCopyMessage('')
    void api.get<Profile>(`/users/by-username/${encodeURIComponent(username)}`, { signal: controller.signal })
      .then(async (value) => {
        if (controller.signal.aborted) return
        setProfile(value)
        if (!value.is_me) {
          try {
            const friends = await api.get<{ user_id: number }[]>('/friends', { signal: controller.signal })
            if (!controller.signal.aborted) setIsFriend(Array.isArray(friends) && friends.some((f) => f.user_id === value.id))
          } catch {
            if (!controller.signal.aborted) setRelationshipError('Could not check friendship. Reload to try again.')
          }
        }
      })
      .catch(() => { if (!controller.signal.aborted) setError('Could not load this profile.') })
    return () => controller.abort()
  }, [username])

  async function removeFriend() {
    if (!profile || busy) return
    setBusy(true); setRelationshipError('')
    try { await api.delete(`/friends/${profile.id}`); setIsFriend(false) }
    catch (e) { setRelationshipError(e instanceof Error ? e.message : 'Could not remove friend.') }
    finally { setBusy(false) }
  }

  return <Card className="space-y-5 p-6">
    <h1 className="text-2xl font-semibold">Profile</h1>
    {relationshipError && <Alert tone="danger">{relationshipError}</Alert>}
    {chat.error && <Alert tone="danger">{chat.error}</Alert>}
    {error && <Alert tone="danger">{error}</Alert>}
    {!profile && !error && <p role="status">Loading profile…</p>}
    {profile && <>
      <div className="flex flex-wrap items-center gap-4">
        <Avatar name={profile.username} src={profile.avatar_url ?? undefined} size="lg" />
        <div><h2 className="text-xl font-semibold">{profile.username}</h2>
          <p className="text-sm text-ink-muted">Member since {new Date(profile.created_at).toLocaleDateString()}</p>
        </div>
        <div className="flex gap-2 sm:ml-auto">
          {profile.is_me && <Link className="inline-block rounded-full bg-brand px-4 py-2 text-white"
            to={`/profile/${encodeURIComponent(profile.username)}/edit`}>Edit profile</Link>}
          {!profile.is_me && isFriend && <>
            <Button disabled={busy || chat.busy} onClick={() => void chat.start(profile.id)}>Chat</Button>
            <Button variant="danger" disabled={busy || chat.busy} onClick={() => void removeFriend()}>Remove</Button>
          </>}
        </div>
      </div>
      <div className="space-y-2">
        <p className="text-sm font-medium">User ID</p>
        <div className="flex flex-wrap items-center gap-3">
          <code className="select-all break-all rounded bg-surface-muted px-3 py-2">{profile.public_id}</code>
          <Button type="button" variant="secondary" size="sm" onClick={() => {
            void (async () => {
              try { await navigator.clipboard.writeText(profile.public_id); setCopyMessage('Copied.') }
              catch { setCopyMessage('Copy unavailable. Select and copy the ID.') }
            })()
          }}>Copy user ID</Button>
        </div>
        {copyMessage && <p role="status" className="text-sm">{copyMessage}</p>}
      </div>
      <section><h3 className="font-semibold">About</h3>
        <p className="mt-2 whitespace-pre-wrap break-words">{profile.bio || 'No bio yet.'}</p>
      </section>
    </>}
  </Card>
}
