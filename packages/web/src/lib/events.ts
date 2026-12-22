import { api } from '@/lib/api'
import type { EventCreateInput, EventItem, EventList, ParticipantList } from '@/types/events'

function buildQuery(params: Record<string, string | number | undefined>): string {
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== '') search.set(key, String(value))
  }
  const qs = search.toString()
  return qs ? `?${qs}` : ''
}

export function listEvents(params: { page?: number; limit?: number } = {}) {
  return api.get<EventList>(`/events${buildQuery({ page: params.page, limit: params.limit })}`)
}

export function getEvent(eventId: number | string) {
  return api.get<EventItem>(`/events/${encodeURIComponent(String(eventId))}`)
}

export function createEvent(input: EventCreateInput) {
  return api.post<EventItem>('/events', input)
}

export function rsvpEvent(eventId: number) {
  return api.post<EventItem>(`/events/${eventId}/rsvp`)
}

export async function cancelRsvp(eventId: number) {
  await api.delete<void>(`/events/${eventId}/rsvp`)
}

export function cancelEvent(eventId: number, reason?: string) {
  return api.post<EventItem>(`/events/${eventId}/cancel`, reason ? { reason } : {})
}

export function listEventParticipants(eventId: number, params: { page?: number; limit?: number } = {}) {
  return api.get<ParticipantList>(
    `/events/${eventId}/participants${buildQuery({ page: params.page, limit: params.limit })}`,
  )
}
