import { ApiError } from '@/lib/api'
import { useAuthStore } from '@/stores/auth'
import type {
  Community,
  CommunityListFilters,
  CommunityMember,
  CommunityMemberPage,
  CommunityPage,
  CommunityPostPage,
  CommunityRole,
  CreateCommunityInput,
  Page,
  PageParams,
  UpdateCommunityInput,
} from '@/types/communities'
import type { User } from '@/types/models'

/**
 * Stateful in-memory communities for mock mode. Mirrors the backend rules in
 * docs/handoff/community-api-contract.md: PUBLIC-only direct joining,
 * OWNER/MEMBER roles, page envelopes, and viewer_role/member_count derived
 * from the member list so they can never disagree with the roster.
 */

type MemberStatus = 'ACTIVE' | 'LEFT' | 'REMOVED'

type StoredMember = {
  user_id: number
  public_id: string
  username: string
  avatar_url: string | null
  role: CommunityRole
  status: MemberStatus
  joined_at: string
}

type StoredCommunity = {
  id: number
  slug: string
  name: string
  description: string
  visibility: 'PUBLIC'
  owner_id: number
  created_at: string
  archived_at: string | null
  members: StoredMember[]
}

const publicIdFor = (id: number, username: string) =>
  `SN-${username.slice(0, 4).toUpperCase()}-${String(id).padStart(4, '0')}`

const member = (
  userId: number,
  username: string,
  role: CommunityRole,
  joinedAt: string,
  status: MemberStatus = 'ACTIVE',
): StoredMember => ({
  user_id: userId,
  public_id: publicIdFor(userId, username),
  username,
  avatar_url: null,
  role,
  status,
  joined_at: joinedAt,
})

/** Users the mock backend knows about (for transfer-ownership 404 vs 409). */
const KNOWN_USER_IDS = new Set([1, 2, 3, 4])

/** Users encountered during this mock session (auth + joins). */
let encounteredUserIds: Set<number> = new Set(KNOWN_USER_IDS)

let communities: StoredCommunity[] = []
let nextCommunityId = 1

export function resetMockCommunities() {
  encounteredUserIds = new Set(KNOWN_USER_IDS)
  communities = [
    {
      id: 1,
      slug: 'heilbronn-climbers',
      name: 'Heilbronn Climbers',
      description: 'Bouldering and rope climbing around Heilbronn. Weekly meetups.',
      visibility: 'PUBLIC',
      owner_id: 1,
      created_at: '2026-12-01T10:00:00Z',
      archived_at: null,
      members: [
        member(1, 'alice', 'OWNER', '2026-12-01T10:00:00Z'),
        member(2, 'bob', 'MEMBER', '2026-12-01T12:00:00Z'),
        member(4, 'dave', 'MEMBER', '2026-12-04T09:00:00Z'),
      ],
    },
    {
      id: 2,
      slug: 'board-game-nights',
      name: 'Board Game Nights',
      description: 'Tabletop games every second Thursday. Beginners welcome.',
      visibility: 'PUBLIC',
      owner_id: 2,
      created_at: '2026-12-02T18:30:00Z',
      archived_at: null,
      members: [
        member(2, 'bob', 'OWNER', '2026-12-02T18:30:00Z'),
        member(1, 'alice', 'MEMBER', '2026-12-02T19:00:00Z'),
      ],
    },
    {
      id: 3,
      slug: 'retro-synth-circle',
      name: 'Retro Synth Circle',
      description: 'Public group for sharing analog gear and patches.',
      visibility: 'PUBLIC',
      owner_id: 3,
      created_at: '2026-12-03T08:15:00Z',
      archived_at: null,
      members: [member(3, 'carol', 'OWNER', '2026-12-03T08:15:00Z')],
    },
  ]
  nextCommunityId = 4
}

resetMockCommunities()

const apiErr = (status: number, code: ApiError['code'], message: string) =>
  new ApiError({ code, message, status })

function requireActor(): User {
  const user = useAuthStore.getState().user
  if (!user) throw apiErr(401, 'UNAUTHENTICATED', 'Authentication required.')
  encounteredUserIds.add(user.id)
  return user
}

function findCommunity(slug: string, includeArchived = false): StoredCommunity {
  const found = communities.find((c) => c.slug === slug && (includeArchived || c.archived_at === null))
  if (!found) throw apiErr(404, 'NOT_FOUND', 'Community not found.')
  return found
}

const activeMembers = (c: StoredCommunity) => c.members.filter((m) => m.status === 'ACTIVE')

const viewerMembership = (c: StoredCommunity, userId: number) =>
  c.members.find((m) => m.user_id === userId && m.status === 'ACTIVE')

const toCommunity = (c: StoredCommunity, viewerId: number): Community => ({
  id: c.id,
  owner_id: c.owner_id,
  owner_username: c.members.find((m) => m.user_id === c.owner_id)?.username ?? '',
  name: c.name,
  slug: c.slug,
  description: c.description,
  visibility: c.visibility,
  member_count: activeMembers(c).length,
  viewer_role: viewerMembership(c, viewerId)?.role ?? null,
  created_at: c.created_at,
})

const toMember = ({ status: _status, ...rest }: StoredMember): CommunityMember => rest

function pageParams(params: PageParams) {
  const page = params.page ?? 1
  const limit = params.limit ?? 20
  if (!Number.isInteger(page) || page < 1 || !Number.isInteger(limit) || limit < 1 || limit > 100) {
    throw apiErr(422, 'INVALID_PAYLOAD', 'Invalid page or limit.')
  }
  return { page, limit }
}

function paginate<T>(all: T[], params: PageParams): Page<T> {
  const { page, limit } = pageParams(params)
  const offset = (page - 1) * limit
  const slice = all.slice(offset, offset + limit)
  return { items: slice, total: all.length, page, limit, has_more: offset + slice.length < all.length }
}

const slugify = (name: string) => {
  const base = name.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '') || 'community'
  let slug = base
  let suffix = 2
  while (communities.some((c) => c.slug === slug)) slug = `${base}-${suffix++}`
  return slug
}

const requireOwner = (c: StoredCommunity, userId: number) => {
  if (viewerMembership(c, userId)?.role !== 'OWNER') {
    throw apiErr(403, 'FORBIDDEN', 'Only the community owner can do this.')
  }
}

export async function listCommunities(filters: CommunityListFilters = {}): Promise<CommunityPage> {
  const actor = requireActor()
  const q = filters.q?.trim().toLowerCase() ?? ''
  const numericId = /^\d+$/.test(q) && Number(q) <= 2_147_483_647 ? Number(q) : null

  const matched = communities
    .filter((c) => c.archived_at === null)
    .filter((c) => !q || c.name.toLowerCase().includes(q) || c.id === numericId)
    .filter((c) => {
      if (filters.scope === 'joined') return viewerMembership(c, actor.id) !== undefined
      if (filters.scope === 'owned') return c.owner_id === actor.id
      return true
    })
    .sort((a, b) =>
      filters.sort === 'name'
        ? a.name.toLowerCase().localeCompare(b.name.toLowerCase()) || a.id - b.id
        : b.created_at.localeCompare(a.created_at) || b.id - a.id,
    )

  const page = paginate(matched, filters)
  return { ...page, items: page.items.map((c) => toCommunity(c, actor.id)) }
}

export async function createCommunity(input: CreateCommunityInput): Promise<Community> {
  const actor = requireActor()
  const name = input.name.trim()
  const description = input.description.trim()
  if (name.length < 3 || name.length > 80) throw apiErr(422, 'INVALID_PAYLOAD', 'Name must be 3–80 characters.')
  if (description.length > 2000) throw apiErr(422, 'INVALID_PAYLOAD', 'Description is too long.')
  if (input.visibility !== undefined && input.visibility !== 'PUBLIC') {
    throw apiErr(422, 'INVALID_PAYLOAD', 'Only PUBLIC communities are supported.')
  }

  const now = new Date().toISOString()
  const stored: StoredCommunity = {
    id: nextCommunityId++,
    slug: slugify(name),
    name,
    description,
    visibility: 'PUBLIC',
    owner_id: actor.id,
    created_at: now,
    archived_at: null,
    members: [member(actor.id, actor.username, 'OWNER', now)],
  }
  communities.push(stored)
  return toCommunity(stored, actor.id)
}

export async function getCommunity(slug: string): Promise<Community> {
  const actor = requireActor()
  return toCommunity(findCommunity(slug), actor.id)
}

export async function updateCommunity(slug: string, input: UpdateCommunityInput): Promise<Community> {
  const actor = requireActor()
  const stored = findCommunity(slug)
  requireOwner(stored, actor.id)
  if (input.name === undefined && input.description === undefined) {
    throw apiErr(422, 'INVALID_PAYLOAD', 'Nothing to update.')
  }
  // Validate all supplied fields before applying any change.
  let nextName: string | undefined
  let nextDescription: string | undefined
  if (input.name !== undefined) {
    const name = input.name.trim()
    if (name.length < 3 || name.length > 80) throw apiErr(422, 'INVALID_PAYLOAD', 'Name must be 3–80 characters.')
    nextName = name
  }
  if (input.description !== undefined) {
    const description = input.description.trim()
    if (description.length > 2000) throw apiErr(422, 'INVALID_PAYLOAD', 'Description is too long.')
    nextDescription = description
  }
  if (nextName !== undefined) stored.name = nextName
  if (nextDescription !== undefined) stored.description = nextDescription
  return toCommunity(stored, actor.id)
}

export async function archiveCommunity(slug: string): Promise<void> {
  const actor = requireActor()
  const stored = findCommunity(slug, true)
  requireOwner(stored, actor.id)
  if (stored.archived_at !== null) return // repeated archive is a no-op (204) for the owner
  stored.archived_at = new Date().toISOString()
}

export async function joinCommunity(slug: string): Promise<Community> {
  const actor = requireActor()
  const stored = findCommunity(slug)
  const existing = stored.members.find((m) => m.user_id === actor.id)
  if (existing?.status === 'REMOVED') {
    throw apiErr(403, 'FORBIDDEN', 'You were removed from this community.')
  }
  if (existing?.status === 'ACTIVE') return toCommunity(stored, actor.id) // idempotent
  if (existing) {
    existing.status = 'ACTIVE'
    existing.role = 'MEMBER'
  } else {
    stored.members.push(member(actor.id, actor.username, 'MEMBER', new Date().toISOString()))
  }
  return toCommunity(stored, actor.id)
}

export async function leaveCommunity(slug: string): Promise<void> {
  const actor = requireActor()
  const stored = findCommunity(slug)
  const mine = viewerMembership(stored, actor.id)
  if (!mine) return // idempotent no-op
  if (mine.role === 'OWNER') {
    throw apiErr(409, 'CONFLICT', 'Transfer ownership before leaving.')
  }
  mine.status = 'LEFT'
}

export async function listCommunityMembers(slug: string, params: PageParams = {}): Promise<CommunityMemberPage> {
  const actor = requireActor()
  const stored = findCommunity(slug)
  if (!viewerMembership(stored, actor.id)) {
    throw apiErr(403, 'FORBIDDEN', 'Only members can see the member list.')
  }
  const roster = activeMembers(stored)
    .slice()
    .sort((a, b) => a.joined_at.localeCompare(b.joined_at) || a.user_id - b.user_id)
    .map(toMember)
  return paginate(roster, params)
}

export async function removeCommunityMember(slug: string, userId: number): Promise<void> {
  const actor = requireActor()
  const stored = findCommunity(slug)
  requireOwner(stored, actor.id)
  if (userId === actor.id) throw apiErr(409, 'CONFLICT', 'Transfer ownership before leaving.')
  const target = stored.members.find((m) => m.user_id === userId)
  if (!target || target.status === 'LEFT') throw apiErr(404, 'NOT_FOUND', 'Member not found.')
  target.status = 'REMOVED' // re-removing a REMOVED member is a no-op (204)
}

export async function transferOwnership(slug: string, userId: number): Promise<Community> {
  const actor = requireActor()
  const stored = findCommunity(slug)
  requireOwner(stored, actor.id)
  if (userId === actor.id) throw apiErr(409, 'CONFLICT', 'You already own this community.')
  const isKnown =
    KNOWN_USER_IDS.has(userId) ||
    encounteredUserIds.has(userId) ||
    stored.members.some((m) => m.user_id === userId)
  if (!isKnown) {
    throw apiErr(404, 'NOT_FOUND', 'User not found.')
  }
  const target = viewerMembership(stored, userId)
  if (!target) throw apiErr(409, 'CONFLICT', 'The new owner must be an active member.')
  viewerMembership(stored, actor.id)!.role = 'MEMBER'
  target.role = 'OWNER'
  stored.owner_id = userId
  return toCommunity(stored, actor.id)
}

export async function listCommunityPosts(slug: string, params: PageParams = {}): Promise<CommunityPostPage> {
  const actor = requireActor()
  const stored = findCommunity(slug)
  if (!viewerMembership(stored, actor.id)) {
    throw apiErr(403, 'FORBIDDEN', 'Only members can read community posts.')
  }
  // The mock has no post store yet; the envelope shape is the contract.
  return paginate([], params)
}
