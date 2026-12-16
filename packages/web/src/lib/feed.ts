import { api } from '@/lib/api'
import type {
  ProfileFriendsPageDto, ShareInput, TimelineContentType,
  TimelineItemDto, TimelinePageDto, TimelinePostDto,
} from '@/types/feed'

export type TimelineOptions = {
  type?: TimelineContentType
  limit?: number
  before?: string
}

function query(options: Record<string, string | number | undefined>): string {
  const params = new URLSearchParams()
  for (const [name, value] of Object.entries(options)) {
    if (value !== undefined) params.set(name, String(value))
  }
  return params.size ? `?${params.toString()}` : ''
}

export function getFeed(options: TimelineOptions & { scope?: 'all' | 'friends' } = {}) {
  return api.get<TimelinePageDto>(`/feed${query({ ...options })}`)
}

export function getProfileContent(userId: number, options: TimelineOptions = {}) {
  return api.get<TimelinePageDto>(`/users/${userId}/content${query({ ...options })}`)
}

export function getProfileFriends(userId: number, options: { page?: number; limit?: number } = {}) {
  return api.get<ProfileFriendsPageDto>(`/users/${userId}/friends${query({ ...options })}`)
}

export function getPost(postId: number) {
  return api.get<TimelinePostDto>(`/posts/${postId}`)
}

export function createShare(input: ShareInput) {
  return api.post<TimelineItemDto>('/shares', input)
}

export function removeShare(shareId: number) {
  return api.delete<void>(`/shares/${shareId}`)
}
