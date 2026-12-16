import { beforeEach, describe, expect, it } from 'vitest'
import {
  archiveCommunity,
  createCommunity,
  getCommunity,
  joinCommunity,
  leaveCommunity,
  listCommunityMembers,
  listCommunities,
  listCommunityPosts,
  removeCommunityMember,
  resetMockCommunities,
  transferOwnership,
  updateCommunity,
} from '@/lib/mock/communities'
import { useAuthStore } from '@/stores/auth'
import type { User } from '@/types/models'

const makeUser = (id: number, username: string): User => ({
  id,
  email: `${username}@example.com`,
  username,
  role: 'USER',
  isActive: true,
  createdAt: new Date('2026-12-01T00:00:00.000Z'),
})

const alice = makeUser(1, 'alice')
const bob = makeUser(2, 'bob')
const carol = makeUser(3, 'carol')
const dave = makeUser(4, 'dave')

const asUser = (user: User) => useAuthStore.setState({ status: 'authenticated', user })

describe('mock communities transport', () => {
  beforeEach(() => {
    resetMockCommunities()
    asUser(alice)
  })

  it('rejects unauthenticated requests with 401 UNAUTHENTICATED', async () => {
    useAuthStore.setState({ status: 'guest', user: null })
    await expect(listCommunities()).rejects.toMatchObject({ code: 'UNAUTHENTICATED', status: 401 })
  })

  it('returns a page envelope with viewer_role and member_count derived per viewer', async () => {
    const page = await listCommunities()
    expect(page).toMatchObject({ total: 3, page: 1, limit: 20, has_more: false })
    expect(page.items.map((c) => [c.slug, c.viewer_role, c.member_count])).toEqual([
      ['retro-synth-circle', null, 1],
      ['board-game-nights', 'MEMBER', 2],
      ['heilbronn-climbers', 'OWNER', 3],
    ])
  })

  it('searches by name substring and by exact numeric id', async () => {
    expect((await listCommunities({ q: 'climb' })).items.map((c) => c.id)).toEqual([1])
    expect((await listCommunities({ q: '2' })).items.map((c) => c.id)).toEqual([2])
  })

  it('filters by scope=joined and scope=owned', async () => {
    expect((await listCommunities({ scope: 'owned' })).items.map((c) => c.id)).toEqual([1])
    expect((await listCommunities({ scope: 'joined' })).total).toBe(2)
  })

  it('paginates with has_more', async () => {
    const page = await listCommunities({ page: 1, limit: 2 })
    expect(page.items).toHaveLength(2)
    expect(page.has_more).toBe(true)
  })

  it('joins directly and idempotently; a removed member cannot rejoin', async () => {
    asUser(carol)
    const joined = await joinCommunity('heilbronn-climbers')
    expect(joined.viewer_role).toBe('MEMBER')
    expect(joined.member_count).toBe(4)
    expect((await joinCommunity('heilbronn-climbers')).member_count).toBe(4)

    await leaveCommunity('heilbronn-climbers')
    expect((await getCommunity('heilbronn-climbers')).viewer_role).toBeNull()

    asUser(alice)
    await removeCommunityMember('heilbronn-climbers', dave.id)
    asUser(dave)
    await expect(joinCommunity('heilbronn-climbers')).rejects.toMatchObject({ code: 'FORBIDDEN', status: 403 })
  })

  it('blocks the owner from leaving and non-owners from archiving', async () => {
    await expect(leaveCommunity('heilbronn-climbers')).rejects.toMatchObject({ code: 'CONFLICT', status: 409 })
    asUser(bob)
    await expect(archiveCommunity('heilbronn-climbers')).rejects.toMatchObject({ code: 'FORBIDDEN', status: 403 })
  })

  it('hides the roster and posts from non-members', async () => {
    asUser(carol)
    await expect(listCommunityMembers('heilbronn-climbers')).rejects.toMatchObject({ code: 'FORBIDDEN', status: 403 })
    await expect(listCommunityPosts('heilbronn-climbers')).rejects.toMatchObject({ code: 'FORBIDDEN', status: 403 })

    asUser(alice)
    const roster = await listCommunityMembers('heilbronn-climbers')
    expect(roster.items.map((m) => m.username)).toEqual(['alice', 'bob', 'dave'])
    expect(roster.items[0]?.public_id).toBe('SN-ALIC-0001')
  })

  it('transfers ownership atomically and validates the target', async () => {
    await expect(transferOwnership('heilbronn-climbers', carol.id)).rejects.toMatchObject({ code: 'CONFLICT', status: 409 })
    await expect(transferOwnership('heilbronn-climbers', 999)).rejects.toMatchObject({ code: 'NOT_FOUND', status: 404 })

    const after = await transferOwnership('heilbronn-climbers', bob.id)
    expect(after.owner_id).toBe(bob.id)
    expect(after.viewer_role).toBe('MEMBER')

    asUser(bob)
    expect((await getCommunity('heilbronn-climbers')).viewer_role).toBe('OWNER')
  })

  it('archives soft: reads 404, lists exclude it, repeat archive is a no-op', async () => {
    await archiveCommunity('heilbronn-climbers')
    await expect(getCommunity('heilbronn-climbers')).rejects.toMatchObject({ code: 'NOT_FOUND', status: 404 })
    expect((await listCommunities()).total).toBe(2)
    await expect(archiveCommunity('heilbronn-climbers')).resolves.toBeUndefined()
  })

  it('creates communities with the creator as OWNER and rejects PRIVATE', async () => {
    const created = await createCommunity({ name: 'Chess Club', description: 'Weekly chess.' })
    expect(created.slug).toBe('chess-club')
    expect(created.viewer_role).toBe('OWNER')
    expect(created.member_count).toBe(1)
    expect(created.visibility).toBe('PUBLIC')

    await expect(
      createCommunity({ name: 'Chess Club', description: '', visibility: 'PRIVATE' as unknown as 'PUBLIC' }),
    ).rejects.toMatchObject({ code: 'INVALID_PAYLOAD', status: 422 })
  })

  it('updates name/description for the owner only', async () => {
    const updated = await updateCommunity('heilbronn-climbers', { description: 'New description.' })
    expect(updated.description).toBe('New description.')
    asUser(bob)
    await expect(updateCommunity('heilbronn-climbers', { name: 'Nope' })).rejects.toMatchObject({ code: 'FORBIDDEN', status: 403 })
  })

  it('does not mutate stored data when an update is rejected (validation ordering)', async () => {
    await expect(
      updateCommunity('heilbronn-climbers', { name: 'Valid New Name', description: 'x'.repeat(2001) }),
    ).rejects.toMatchObject({ code: 'INVALID_PAYLOAD', status: 422 })
    const after = await getCommunity('heilbronn-climbers')
    expect(after.name).toBe('Heilbronn Climbers')
  })

  it('can transfer ownership to a newly joined user', async () => {
    const eve = makeUser(5, 'eve')
    asUser(eve)
    await joinCommunity('heilbronn-climbers')
    asUser(alice)
    const after = await transferOwnership('heilbronn-climbers', eve.id)
    expect(after.owner_id).toBe(eve.id)
  })

  it('enforces owner check before idempotent archive (no bypass after archive)', async () => {
    asUser(alice)
    await archiveCommunity('heilbronn-climbers')
    asUser(bob)
    await expect(archiveCommunity('heilbronn-climbers')).rejects.toMatchObject({ code: 'FORBIDDEN', status: 403 })
  })
})
