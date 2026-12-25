import { useState, type FormEvent } from 'react'
import { archiveCommunity, updateCommunity } from '@/lib/communities'
import { communityErrorMessage } from '@/lib/communityErrors'
import type { Community } from '@/types/communities'
import { Button, Card, CardContent, CardHeader, CardTitle, Input, Textarea } from '@/components/ui'

type Props = {
  community: Community
  onUpdated: (community: Community) => void
  onArchived: () => void
}

/**
 * Owner-only settings (contract §5): edit name/description, archive.
 * Transfer and member removal live in the member list.
 */
export function CommunityOwnerPanel({ community, onUpdated, onArchived }: Props) {
  const [editing, setEditing] = useState(false)
  const [name, setName] = useState(community.name)
  const [description, setDescription] = useState(community.description)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const trimmedName = name.trim()
  const nameValid = trimmedName.length >= 3 && trimmedName.length <= 80
  const descriptionValid = description.trim().length <= 2000

  function startEditing() {
    setName(community.name)
    setDescription(community.description)
    setError('')
    setEditing(true)
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy || !nameValid || !descriptionValid) return
    setBusy(true)
    setError('')
    try {
      const updated = await updateCommunity(community.slug, {
        name: trimmedName,
        description: description.trim(),
      })
      onUpdated(updated)
      setEditing(false)
    } catch (caught) {
      setError(communityErrorMessage(caught, 'Could not save the changes.'))
    } finally {
      setBusy(false)
    }
  }

  async function archive() {
    if (busy) return
    const question = `Archive ${community.name}? Members lose access to it and its posts. This cannot be undone from the app.`
    if (!window.confirm(question)) return
    setBusy(true)
    setError('')
    try {
      await archiveCommunity(community.slug)
      onArchived()
    } catch (caught) {
      setError(communityErrorMessage(caught, 'Could not archive the community.'))
      setBusy(false)
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Owner settings</CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        {editing ? (
          <form onSubmit={save} className="space-y-3">
            <Input
              label="Name"
              value={name}
              maxLength={80}
              disabled={busy}
              error={nameValid ? undefined : 'The name must be 3 to 80 characters.'}
              onChange={(event) => setName(event.target.value)}
            />
            <Textarea
              label="Description"
              rows={3}
              value={description}
              maxLength={2000}
              disabled={busy}
              onChange={(event) => setDescription(event.target.value)}
            />
            <div className="flex gap-2">
              <Button type="submit" disabled={busy || !nameValid || !descriptionValid}>
                {busy ? 'Saving…' : 'Save changes'}
              </Button>
              <Button type="button" variant="secondary" disabled={busy} onClick={() => setEditing(false)}>
                Cancel
              </Button>
            </div>
          </form>
        ) : (
          <div className="flex flex-wrap gap-2">
            <Button type="button" variant="secondary" disabled={busy} onClick={startEditing}>
              Edit community
            </Button>
            <Button type="button" variant="ghost" disabled={busy} onClick={() => void archive()}>
              Archive community
            </Button>
          </div>
        )}
        <p className="text-xs text-ink-muted">
          To leave this community, first make another member the owner in the member list.
        </p>
        {error && (
          <p role="alert" className="text-sm text-danger">
            {error}
          </p>
        )}
      </CardContent>
    </Card>
  )
}
