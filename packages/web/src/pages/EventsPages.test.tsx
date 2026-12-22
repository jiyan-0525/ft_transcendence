import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import * as eventsApi from '@/lib/events'
import EventsPage from './EventsPage'
import EventDetailPage from './EventDetailPage'

vi.mock('@/lib/events', () => ({
  listEvents: vi.fn(),
  getEvent: vi.fn(),
  createEvent: vi.fn(),
  rsvpEvent: vi.fn(),
  cancelRsvp: vi.fn(),
  cancelEvent: vi.fn(),
  listEventParticipants: vi.fn(),
}))

const sampleEvent = {
  id: 1,
  organizer_id: 2,
  organizer_username: 'alex',
  organizer_avatar_url: null,
  title: 'Heilbronn Tech Meetup',
  description: 'Casual evening talks.',
  location: '42 Heilbronn',
  starts_at: '2027-01-15T18:00:00Z',
  ends_at: '2027-01-15T20:00:00Z',
  capacity: 20,
  status: 'SCHEDULED' as const,
  cover_media_id: null,
  cover_url: null,
  cancellation_reason: null,
  cancelled_at: null,
  created_at: '2026-12-01T00:00:00Z',
  updated_at: '2026-12-01T00:00:00Z',
  confirmed_count: 5,
  remaining_places: 15,
  is_organizer: false,
  my_rsvp_status: null as 'GOING' | 'CANCELLED' | 'REMOVED' | null,
  can_rsvp: true,
  rsvp_blocked_reason: null,
}

describe('EventsPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('lists events and toggles RSVP', async () => {
    vi.mocked(eventsApi.listEvents)
      .mockResolvedValueOnce({ items: [sampleEvent], total: 1, page: 1, limit: 20, has_more: false })
      .mockResolvedValueOnce({
        items: [{ ...sampleEvent, my_rsvp_status: 'GOING', confirmed_count: 6, can_rsvp: false }],
        total: 1,
        page: 1,
        limit: 20,
        has_more: false,
      })
    vi.mocked(eventsApi.rsvpEvent).mockResolvedValue({
      ...sampleEvent,
      my_rsvp_status: 'GOING',
      confirmed_count: 6,
      can_rsvp: false,
    })

    render(
      <MemoryRouter>
        <EventsPage />
      </MemoryRouter>,
    )

    expect(await screen.findByText('Heilbronn Tech Meetup')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'RSVP' }))

    await waitFor(() => {
      expect(eventsApi.rsvpEvent).toHaveBeenCalledWith(1)
    })
    expect(await screen.findByRole('button', { name: 'Going' })).toBeInTheDocument()
  })
})

describe('EventDetailPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('renders event details and participants for organizer', async () => {
    vi.mocked(eventsApi.getEvent).mockResolvedValue({ ...sampleEvent, is_organizer: true })
    vi.mocked(eventsApi.listEventParticipants).mockResolvedValue({
      items: [
        {
          user_id: 3,
          username: 'bob',
          avatar_url: null,
          status: 'GOING',
          registered_at: '2026-12-02T00:00:00Z',
        },
      ],
      total: 1,
      page: 1,
      limit: 20,
      has_more: false,
    })

    render(
      <MemoryRouter initialEntries={['/events/1']}>
        <Routes>
          <Route path="/events/:id" element={<EventDetailPage />} />
        </Routes>
      </MemoryRouter>,
    )

    expect(await screen.findByText('Heilbronn Tech Meetup')).toBeInTheDocument()
    expect(await screen.findByText('bob')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Cancel event' })).toBeInTheDocument()
  })

  it('reloads event after cancelling RSVP (204 empty response)', async () => {
    vi.mocked(eventsApi.getEvent)
      .mockResolvedValueOnce({
        ...sampleEvent,
        my_rsvp_status: 'GOING',
        confirmed_count: 6,
        can_rsvp: false,
      })
      .mockResolvedValueOnce({
        ...sampleEvent,
        my_rsvp_status: null,
        confirmed_count: 5,
        can_rsvp: true,
      })
    vi.mocked(eventsApi.cancelRsvp).mockResolvedValue(undefined)

    render(
      <MemoryRouter initialEntries={['/events/1']}>
        <Routes>
          <Route path="/events/:id" element={<EventDetailPage />} />
        </Routes>
      </MemoryRouter>,
    )

    expect(await screen.findByText('Heilbronn Tech Meetup')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Going' }))

    await waitFor(() => {
      expect(eventsApi.cancelRsvp).toHaveBeenCalledWith(1)
    })
    expect(await screen.findByRole('button', { name: 'RSVP' })).toBeInTheDocument()
    expect(screen.getByText('Heilbronn Tech Meetup')).toBeInTheDocument()
  })
})
