import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { cancelEvent, cancelRsvp, getEvent, listEventParticipants, rsvpEvent } from '@/lib/events'
import type { EventItem, EventParticipant } from '@/types/events'
import { Button, Card, CardContent, CardHeader, CardTitle, EmptyState } from '@/components/ui'

function formatDateTime(iso: string) {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  return date.toLocaleString()
}

export default function EventDetailPage() {
  const { id = '' } = useParams<{ id: string }>()
  const [event, setEvent] = useState<EventItem | null>(null)
  const [participants, setParticipants] = useState<EventParticipant[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [actionError, setActionError] = useState('')

  useEffect(() => {
    if (!id) {
      setLoading(false)
      setError('Event not found.')
      return
    }
    let active = true
    setLoading(true)
    setError('')

    getEvent(id)
      .then(async (detail) => {
        if (!active) return
        setEvent(detail)
        if (detail.is_organizer) {
          try {
            const page = await listEventParticipants(detail.id)
            if (active) setParticipants(page.items)
          } catch {
            if (active) setParticipants([])
          }
        }
      })
      .catch(() => {
        if (active) setError('Could not load event.')
      })
      .finally(() => {
        if (active) setLoading(false)
      })

    return () => {
      active = false
    }
  }, [id])

  async function toggleRsvp() {
    if (!event || busy) return
    setBusy(true)
    setActionError('')
    try {
      if (event.my_rsvp_status === 'GOING') {
        await cancelRsvp(event.id)
        setEvent(await getEvent(event.id))
      } else {
        const updated = await rsvpEvent(event.id)
        setEvent(updated)
      }
    } catch {
      setActionError('Could not update RSVP. Please try again.')
    } finally {
      setBusy(false)
    }
  }

  async function handleCancelEvent() {
    if (!event || busy || !event.is_organizer || event.status === 'CANCELLED') return
    setBusy(true)
    setActionError('')
    try {
      const updated = await cancelEvent(event.id)
      setEvent(updated)
    } catch {
      setActionError('Could not cancel event. Please try again.')
    } finally {
      setBusy(false)
    }
  }

  if (loading) return <p className="text-sm text-ink-muted">Loading event...</p>
  if (error || !event) {
    return (
      <div className="space-y-4">
        <p role="alert" className="text-sm text-danger">
          {error || 'Event not found.'}
        </p>
        <Link to="/events" className="text-sm font-medium text-brand hover:underline">
          Back to events
        </Link>
      </div>
    )
  }

  const isGoing = event.my_rsvp_status === 'GOING'
  const canToggle = isGoing || event.can_rsvp

  return (
    <div className="space-y-6">
      <Link to="/events" className="text-sm font-medium text-brand hover:underline">
        ← Back to events
      </Link>

      <Card>
        <CardHeader className="flex flex-row items-start justify-between gap-4">
          <div className="space-y-1">
            <CardTitle className="text-2xl">{event.title}</CardTitle>
            <p className="text-xs text-ink-muted">
              {event.location} · {formatDateTime(event.starts_at)} – {formatDateTime(event.ends_at)}
            </p>
            <p className="text-xs text-ink-muted">
              {event.confirmed_count} / {event.capacity} going · Organizer: {event.organizer_username}
            </p>
          </div>
          <div className="flex items-center gap-2">
            <Button
              type="button"
              variant="secondary"
              size="sm"
              disabled={!canToggle || busy}
              aria-pressed={isGoing}
              onClick={() => void toggleRsvp()}
            >
              {event.status === 'CANCELLED' ? 'Cancelled' : isGoing ? 'Going' : 'RSVP'}
            </Button>
            {event.is_organizer && event.status !== 'CANCELLED' && (
              <Button
                type="button"
                variant="secondary"
                size="sm"
                disabled={busy}
                onClick={() => void handleCancelEvent()}
              >
                Cancel event
              </Button>
            )}
          </div>
        </CardHeader>
        <CardContent>
          <p className="text-sm text-ink-muted">{event.description}</p>
          {actionError && (
            <p role="alert" className="mt-3 text-sm text-danger">
              {actionError}
            </p>
          )}
        </CardContent>
      </Card>

      {event.is_organizer && (
        <Card>
          <CardHeader>
            <CardTitle>Participants</CardTitle>
          </CardHeader>
          <CardContent>
            {participants.length === 0 ? (
              <EmptyState title="No participants yet" description="Share this event to invite people." />
            ) : (
              <ul className="divide-y divide-line">
                {participants.map((p) => (
                  <li key={p.user_id} className="flex items-center justify-between py-2.5 text-sm">
                    <Link
                      to={`/profile/${encodeURIComponent(p.username)}`}
                      className="font-medium text-ink hover:text-brand"
                    >
                      {p.username}
                    </Link>
                    <span className="text-xs text-ink-muted">{p.status}</span>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
      )}
    </div>
  )
}
