export type EventStatus = 'SCHEDULED' | 'CANCELLED'
export type ParticipantStatus = 'GOING' | 'CANCELLED' | 'REMOVED'

export type RsvpBlockedReason =
  | 'EVENT_CANCELLED'
  | 'EVENT_STARTED'
  | 'ALREADY_REGISTERED'
  | 'REMOVED_BY_ORGANIZER'
  | 'EVENT_FULL'

export type EventItem = {
  id: number
  organizer_id: number
  organizer_username: string
  organizer_avatar_url: string | null
  title: string
  description: string
  location: string
  starts_at: string
  ends_at: string
  capacity: number
  status: EventStatus
  cover_media_id: number | null
  cover_url: string | null
  cancellation_reason: string | null
  cancelled_at: string | null
  created_at: string
  updated_at: string
  confirmed_count: number
  remaining_places: number
  is_organizer: boolean
  my_rsvp_status: ParticipantStatus | null
  can_rsvp: boolean
  rsvp_blocked_reason: RsvpBlockedReason | null
}

export type EventList = {
  items: EventItem[]
  total: number
  page: number
  limit: number
  has_more: boolean
}

export type EventCreateInput = {
  title: string
  description: string
  location: string
  starts_at: string
  ends_at: string
  capacity: number
  cover_media_id?: number | null
}

export type EventParticipant = {
  user_id: number
  username: string
  avatar_url: string | null
  status: ParticipantStatus
  registered_at: string
}

export type ParticipantList = {
  items: EventParticipant[]
  total: number
  page: number
  limit: number
  has_more: boolean
}
