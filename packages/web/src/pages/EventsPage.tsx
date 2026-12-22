import { useEffect, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { cancelRsvp, createEvent, listEvents, rsvpEvent } from '@/lib/events'
import type { EventItem } from '@/types/events'
import { Button, Card, CardContent, CardHeader, CardTitle, EmptyState, Input, Textarea } from '@/components/ui'

function formatDateTime(iso: string) {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  return date.toLocaleString()
}

export default function EventsPage() {
  const [events, setEvents] = useState<EventItem[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [busyId, setBusyId] = useState<number | null>(null)
  const [actionError, setActionError] = useState('')

  const [title, setTitle] = useState('')
  const [location, setLocation] = useState('')
  const [description, setDescription] = useState('')
  const [startsAt, setStartsAt] = useState('')
  const [endsAt, setEndsAt] = useState('')
  const [capacity, setCapacity] = useState('20')
  const [creating, setCreating] = useState(false)
  const [createError, setCreateError] = useState('')

  useEffect(() => {
    let active = true
    setLoading(true)
    setError('')

    listEvents()
      .then((page) => {
        if (active) setEvents(page.items)
      })
      .catch(() => {
        if (active) setError('Could not load events.')
      })
      .finally(() => {
        if (active) setLoading(false)
      })

    return () => {
      active = false
    }
  }, [])

  async function handleCreate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (creating || !title.trim() || !location.trim() || !description.trim() || !startsAt || !endsAt) {
      return
    }
    const parsedCapacity = Number.parseInt(capacity, 10)
    if (!Number.isFinite(parsedCapacity) || parsedCapacity < 1) {
      setCreateError('Capacity must be at least 1.')
      return
    }
    setCreating(true)
    setCreateError('')
    try {
      await createEvent({
        title: title.trim(),
        location: location.trim(),
        description: description.trim(),
        starts_at: new Date(startsAt).toISOString(),
        ends_at: new Date(endsAt).toISOString(),
        capacity: parsedCapacity,
      })
      setTitle('')
      setLocation('')
      setDescription('')
      setStartsAt('')
      setEndsAt('')
      setCapacity('20')
      const refreshed = await listEvents()
      setEvents(refreshed.items)
    } catch (err) {
      setCreateError(
        err instanceof Error && err.message
          ? err.message
          : 'Could not create event. Check the date/time and try again.',
      )
    } finally {
      setCreating(false)
    }
  }

  async function toggleRsvp(item: EventItem) {
    if (busyId !== null) return
    setBusyId(item.id)
    setActionError('')
    try {
      if (item.my_rsvp_status === 'GOING') {
        await cancelRsvp(item.id)
      } else {
        await rsvpEvent(item.id)
      }
      const refreshed = await listEvents()
      setEvents(refreshed.items)
    } catch {
      setActionError('Could not update RSVP. Please try again.')
    } finally {
      setBusyId(null)
    }
  }

  if (loading) return <p className="text-sm text-ink-muted">Loading events...</p>
  if (error) return <p role="alert" className="text-sm text-danger">{error}</p>

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold text-ink">Events</h1>

      <Card>
        <CardHeader>
          <CardTitle>Create an event</CardTitle>
        </CardHeader>
        <CardContent>
          <form onSubmit={(e) => void handleCreate(e)} className="space-y-3">
            <Input
              label="Event title"
              placeholder="Event title"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              required
            />
            <Input
              label="Location"
              placeholder="Where is it happening?"
              value={location}
              onChange={(e) => setLocation(e.target.value)}
              required
            />
            <Textarea
              label="Description"
              placeholder="Describe the event"
              rows={2}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              required
            />
            <div className="grid gap-3 sm:grid-cols-3">
              <Input
                label="Starts at"
                type="datetime-local"
                value={startsAt}
                onChange={(e) => setStartsAt(e.target.value)}
                required
              />
              <Input
                label="Ends at"
                type="datetime-local"
                value={endsAt}
                onChange={(e) => setEndsAt(e.target.value)}
                required
              />
              <Input
                label="Capacity"
                type="number"
                min={1}
                value={capacity}
                onChange={(e) => setCapacity(e.target.value)}
                required
              />
            </div>
            {createError && (
              <p role="alert" className="text-sm text-danger">
                {createError}
              </p>
            )}
            <Button type="submit" disabled={creating}>
              {creating ? 'Creating...' : 'Create event'}
            </Button>
          </form>
        </CardContent>
      </Card>

      {actionError && (
        <p role="alert" className="text-sm text-danger">
          {actionError}
        </p>
      )}

      {events.length === 0 ? (
        <EmptyState title="No events yet" description="Create the first event." />
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {events.map((item) => {
            const isGoing = item.my_rsvp_status === 'GOING'
            const canToggle = isGoing || item.can_rsvp
            const buttonLabel =
              item.status === 'CANCELLED'
                ? 'Cancelled'
                : isGoing
                  ? 'Going'
                  : item.rsvp_blocked_reason === 'EVENT_FULL'
                    ? 'Full'
                    : item.rsvp_blocked_reason === 'EVENT_STARTED'
                      ? 'Started'
                      : 'RSVP'
            return (
              <Card key={item.id}>
                <CardHeader>
                  <CardTitle>
                    <Link to={`/events/${item.id}`} className="hover:text-brand">
                      {item.title}
                    </Link>
                  </CardTitle>
                </CardHeader>
                <CardContent className="flex flex-col gap-2">
                  <p className="text-sm text-ink-muted">{item.description}</p>
                  <p className="text-xs text-ink-muted">{item.location}</p>
                  <p className="text-xs text-ink-muted">{formatDateTime(item.starts_at)}</p>
                  <div className="mt-1 flex items-center justify-between gap-3">
                    <p className="text-xs text-ink-muted">
                      {item.confirmed_count} / {item.capacity} going
                    </p>
                    <Button
                      type="button"
                      variant="secondary"
                      size="sm"
                      disabled={!canToggle || busyId === item.id}
                      aria-pressed={isGoing}
                      onClick={() => void toggleRsvp(item)}
                    >
                      {buttonLabel}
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
