import { useEffect, useRef, useState, type FormEvent } from 'react'
import { useParams } from 'react-router-dom'
import { ApiError } from '@/lib/api'
import { profileClient } from '@/lib/profile'
import {
  Alert,
  Avatar,
  Button,
  Card,
  CardContent,
  CardHeader,
  CardTitle,
  Textarea,
} from '@/components/ui'
import type { Profile } from '@/types/profile'

const AVATAR_MAX_BYTES = 2 * 1024 * 1024
const AVATAR_TYPES = ['image/jpeg', 'image/png', 'image/webp']
const BIO_MAX_LENGTH = 500

function avatarProblem(file: File): string | null {
  if (!AVATAR_TYPES.includes(file.type)) return 'Use a JPEG, PNG or WebP image.'
  if (file.size > AVATAR_MAX_BYTES) return 'The image must be 2 MB or smaller.'
  return null
}

export default function ProfilePage() {
  const { username = '' } = useParams<{ username: string }>()
  const [profile, setProfile] = useState<Profile | null>(null)
  const [loading, setLoading] = useState(true)
  const [notFound, setNotFound] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [editing, setEditing] = useState(false)
  const [bioDraft, setBioDraft] = useState('')
  const fileInput = useRef<HTMLInputElement>(null)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setNotFound(false)
    setError('')
    setEditing(false)

    profileClient
      .get(username)
      .then((loaded) => {
        if (!cancelled) setProfile(loaded)
      })
      .catch((caught: unknown) => {
        if (cancelled) return
        if (caught instanceof ApiError && caught.code === 'NOT_FOUND') {
          setNotFound(true)
        } else {
          setError('Could not load this profile. Refresh to try again.')
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })

    return () => {
      cancelled = true
    }
  }, [username])

  async function runAction(action: () => Promise<Profile>) {
    setBusy(true)
    setError('')
    try {
      setProfile(await action())
      return true
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Could not save your changes.')
      return false
    } finally {
      setBusy(false)
    }
  }

  function startEditing() {
    setBioDraft(profile?.bio ?? '')
    setEditing(true)
  }

  async function saveBio(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (await runAction(() => profileClient.updateBio(bioDraft))) {
      setEditing(false)
    }
  }

  async function uploadAvatar(file: File | undefined) {
    if (!file) return
    const problem = avatarProblem(file)
    if (problem) {
      setError(problem)
      return
    }
    await runAction(() => profileClient.uploadAvatar(file))
    if (fileInput.current) fileInput.current.value = ''
  }

  if (loading) {
    return <p role="status">Loading profile…</p>
  }

  if (notFound) {
    return (
      <Card>
        <CardContent>
          <p>No user named <strong>{username}</strong> exists.</p>
        </CardContent>
      </Card>
    )
  }

  if (!profile) {
    return error ? <Alert tone="danger">{error}</Alert> : null
  }

  const isMe = profile.isMe

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader>
          <CardTitle>{profile.username}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          {error ? <Alert tone="danger">{error}</Alert> : null}

          <div className="flex flex-wrap items-center gap-4">
            <Avatar name={profile.username} src={profile.avatarUrl ?? undefined} size="lg" />
            <div>
              <p className="text-sm text-ink-muted">
                Member since {profile.createdAt.toLocaleDateString()}
              </p>
            </div>
          </div>

          {editing ? (
            <form onSubmit={saveBio} className="space-y-3">
              <Textarea
                label="Bio"
                value={bioDraft}
                maxLength={BIO_MAX_LENGTH}
                onChange={(event) => setBioDraft(event.target.value)}
                hint={`${bioDraft.length}/${BIO_MAX_LENGTH}`}
              />
              <div className="flex gap-2">
                <Button type="submit" disabled={busy}>
                  Save bio
                </Button>
                <Button
                  type="button"
                  variant="secondary"
                  disabled={busy}
                  onClick={() => setEditing(false)}
                >
                  Cancel
                </Button>
              </div>
            </form>
          ) : (
            <div className="space-y-3">
              <p>{profile.bio ?? <span className="text-ink-muted">No bio yet.</span>}</p>
              {isMe ? (
                <Button size="sm" variant="secondary" onClick={startEditing}>
                  Edit bio
                </Button>
              ) : null}
            </div>
          )}

          {isMe ? (
            <div className="flex flex-wrap gap-2">
              <input
                ref={fileInput}
                type="file"
                accept={AVATAR_TYPES.join(',')}
                className="sr-only"
                id="avatar-file"
                aria-label="Choose a profile picture"
                onChange={(event) => void uploadAvatar(event.target.files?.[0])}
              />
              <Button
                size="sm"
                disabled={busy}
                onClick={() => fileInput.current?.click()}
              >
                Upload picture
              </Button>
              {profile.avatarUrl ? (
                <Button
                  size="sm"
                  variant="danger"
                  disabled={busy}
                  onClick={() => void runAction(() => profileClient.deleteAvatar())}
                >
                  Remove picture
                </Button>
              ) : null}
            </div>
          ) : null}
        </CardContent>
      </Card>
    </div>
  )
}
