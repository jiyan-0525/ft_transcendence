import { useEffect, useState, type FormEvent } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api } from '@/lib/api'
import { uploadImage } from '@/lib/media'
import { useAuthStore } from '@/stores/auth'
import { Alert, Avatar, Button, Card } from '@/components/ui'
import type { ProfileResponse as Profile } from '@/types/profile'

export default function ProfileEditPage() {
  const { username = '' } = useParams()
  const [profile, setProfile] = useState<Profile | null>(null)
  const [bio, setBio] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [preview, setPreview] = useState<string | null>(null)
  const [progress, setProgress] = useState<number | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')
  useEffect(() => {
    const controller = new AbortController()
    setProfile(null)
    setFile(null)
    setPreview(null)
    setProgress(null)
    setError('')
    setSuccess('')
    void api.get<Profile>(`/users/by-username/${encodeURIComponent(username)}`, { signal: controller.signal })
      .then((value) => { if (!controller.signal.aborted) { setProfile(value); setBio(value.bio ?? '') } })
      .catch(() => { if (!controller.signal.aborted) setError('Could not load this profile.') })
    return () => controller.abort()
  }, [username])

  useEffect(() => {
    if (!file) { setPreview(null); return }
    if (typeof URL.createObjectURL !== 'function') { setPreview(null); return }
    const url = URL.createObjectURL(file)
    setPreview(url)
    return () => {
      if (typeof URL.revokeObjectURL === 'function') URL.revokeObjectURL(url)
    }
  }, [file])

  function accept(updated: Profile, message: string) {
    setProfile(updated)
    useAuthStore.getState().updateAvatar(updated.id, updated.avatar_url)
    setSuccess(message)
  }
  async function run(action: () => Promise<void>) {
    setBusy(true); setError(''); setSuccess('')
    try { await action() }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'Could not save your changes.') }
    finally { setBusy(false) }
  }
  function saveBio(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy) return
    void run(async () => accept(await api.patch<Profile>('/users/me', { bio }), 'Profile saved.'))
  }
  function saveAvatar(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!file || busy) return
    void run(async () => {
      setProgress(0)
      const image = await uploadImage(file, setProgress)
      accept(await api.put<Profile>('/users/me/avatar', { media_id: image.id }), 'Avatar saved.')
      setFile(null)
      setProgress(null)
    })
  }

  return <Card className="space-y-6 p-6" key={username}>
    <h1 className="text-2xl font-semibold">Edit profile</h1>
    <Link className="text-brand underline" to={`/profile/${encodeURIComponent(username)}`}>Back to profile</Link>
    {error && <Alert tone="danger">{error}</Alert>}
    {success && <p role="status">{success}</p>}
    {!profile && !error && <p role="status">Loading profile…</p>}
    {profile && !profile.is_me && <p>You can only edit your own profile.</p>}
    {profile?.is_me && <>
      <div className="flex items-center gap-4"><Avatar name={profile.username} src={profile.avatar_url ?? undefined} size="lg" />
        <span className="font-semibold">{profile.username}</span></div>
      <form onSubmit={saveBio} className="space-y-3">
        <label htmlFor="profile-bio" className="block font-medium">Bio</label>
        <textarea id="profile-bio" className="w-full rounded border border-line p-3" rows={4} maxLength={500}
          value={bio} disabled={busy} onChange={(event) => setBio(event.target.value)} />
        <p className="text-sm text-ink-muted">{bio.length}/500</p>
        <Button type="submit" disabled={busy}>Save profile</Button>
      </form>
      <form onSubmit={saveAvatar} className="space-y-3 border-t border-line pt-5">
        <label htmlFor="avatar-file" className="block font-medium">Choose an avatar</label>
        <input id="avatar-file" type="file" accept="image/jpeg,image/png,image/webp" disabled={busy}
          onChange={(event) => { setFile(event.target.files?.[0] ?? null); setProgress(null); setError(''); setSuccess('') }} />
        <p className="text-sm text-ink-muted">JPEG, PNG or WebP; up to 5 MiB and 20 million pixels.</p>
        {preview && (
          <div className="flex items-center gap-4">
            <img src={preview} alt="Selected avatar preview" className="h-20 w-20 rounded-full object-cover ring-1 ring-line" />
            <p className="text-sm text-ink-muted">{file?.name}</p>
          </div>
        )}
        {progress !== null && (
          <div className="space-y-1">
            <div className="h-2 overflow-hidden rounded-full bg-surface-muted" role="progressbar" aria-label="Avatar upload progress" aria-valuenow={progress} aria-valuemin={0} aria-valuemax={100}>
              <div className="h-full bg-brand transition-all" style={{ width: `${progress}%` }} />
            </div>
            <p className="text-sm text-ink-muted">Uploading… {progress}%</p>
          </div>
        )}
        <div className="flex flex-wrap gap-3">
          <Button type="submit" disabled={busy || !file}>Upload avatar</Button>
          <Button type="button" variant="secondary" disabled={busy || !profile.avatar_url}
            onClick={() => void run(async () => accept(await api.delete<Profile>('/users/me/avatar'), 'Default avatar restored.'))}>
            Use default avatar
          </Button>
        </div>
      </form>
    </>}
  </Card>
}
