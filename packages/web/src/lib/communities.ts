import { api } from '@/lib/api'
import type {
  Community,
  CommunityListFilters,
  CommunityMemberPage,
  CommunityPage,
  CommunityPostPage,
  CreateCommunityInput,
  PageParams,
  UpdateCommunityInput,
} from '@/types/communities'

// One function per contract endpoint (community-api-contract §5–§6).

function buildQuery(params: Record<string, string | number | undefined>): string {
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== '') search.set(key, String(value))
  }
  const qs = search.toString()
  return qs ? `?${qs}` : ''
}

const pathFor = (slug: string) => `/communities/${encodeURIComponent(slug)}`

export function listCommunities(filters: CommunityListFilters = {}) {
  return api.get<CommunityPage>(`/communities${buildQuery({
    q: filters.q?.trim(),
    scope: filters.scope,
    sort: filters.sort,
    page: filters.page,
    limit: filters.limit,
  })}`)
}

export function createCommunity(input: CreateCommunityInput) {
  return api.post<Community>('/communities', input)
}

export function getCommunity(slug: string) {
  return api.get<Community>(pathFor(slug))
}

export function updateCommunity(slug: string, input: UpdateCommunityInput) {
  return api.patch<Community>(pathFor(slug), input)
}

/** Archive (soft delete). The server answers 204 with no body. */
export async function archiveCommunity(slug: string) {
  await api.delete<void>(pathFor(slug))
}

/** Direct join for PUBLIC communities; idempotent on the server. */
export function joinCommunity(slug: string) {
  return api.post<Community>(`${pathFor(slug)}/join`)
}

/** Idempotent. The server answers 204 with no body. */
export async function leaveCommunity(slug: string) {
  await api.post<void>(`${pathFor(slug)}/leave`)
}

export function listCommunityMembers(slug: string, params: PageParams = {}) {
  return api.get<CommunityMemberPage>(`${pathFor(slug)}/members${buildQuery({
    page: params.page,
    limit: params.limit,
  })}`)
}

export async function removeCommunityMember(slug: string, userId: number) {
  await api.delete<void>(`${pathFor(slug)}/members/${userId}`)
}

export function transferOwnership(slug: string, userId: number) {
  return api.post<Community>(`${pathFor(slug)}/transfer-ownership`, { user_id: userId })
}

export function listCommunityPosts(slug: string, params: PageParams = {}) {
  return api.get<CommunityPostPage>(`${pathFor(slug)}/posts${buildQuery({
    page: params.page,
    limit: params.limit,
  })}`)
}
