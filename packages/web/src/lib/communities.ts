import { api } from '@/lib/api'
import type { Community, CommunityMember, CommunityVisibility } from '@/types/communities'

export type CreateCommunityInput = {
  name: string
  description: string
  visibility: CommunityVisibility
}

export function listCommunities() {
  return api.get<Community[]>('/communities')
}

export function createCommunity(input: CreateCommunityInput) {
  return api.post<Community>('/communities', input)
}

export function getCommunity(slug: string) {
  return api.get<Community>(`/communities/${encodeURIComponent(slug)}`)
}

export function joinCommunity(slug: string) {
  return api.post<Community>(`/communities/${encodeURIComponent(slug)}/join`)
}

export function leaveCommunity(slug: string) {
  return api.post(`/communities/${encodeURIComponent(slug)}/leave`)
}

export function listCommunityMembers(slug: string) {
  return api.get<CommunityMember[]>(`/communities/${encodeURIComponent(slug)}/members`)
}
