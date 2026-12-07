import type { Community, CommunityMember } from '@/types/communities'

/**
 * Sample communities for D's pages. Shapes follow types/communities.ts, which is
 * still proposed; update both together once D confirms the contract.
 */
export const sampleCommunities: Community[] = [
  {
    id: 1,
    owner_id: 1,
    owner_username: 'alice',
    name: 'Heilbronn Climbers',
    slug: 'heilbronn-climbers',
    description: 'Bouldering and rope climbing around Heilbronn. Weekly meetups.',
    visibility: 'PUBLIC',
    member_count: 3,
    viewer_role: 'OWNER',
    created_at: '2026-12-01T10:00:00Z',
  },
  {
    id: 2,
    owner_id: 2,
    owner_username: 'bob',
    name: 'Board Game Nights',
    slug: 'board-game-nights',
    description: 'Tabletop games every second Thursday. Beginners welcome.',
    visibility: 'PUBLIC',
    member_count: 2,
    viewer_role: 'MEMBER',
    created_at: '2026-12-02T18:30:00Z',
  },
  {
    id: 3,
    owner_id: 3,
    owner_username: 'carol',
    name: 'Retro Synth Circle',
    slug: 'retro-synth-circle',
    description: 'Private group for sharing analog gear and patches.',
    visibility: 'PRIVATE',
    member_count: 1,
    viewer_role: null,
    created_at: '2026-12-03T08:15:00Z',
  },
]

export const sampleCommunityMembers: Record<string, CommunityMember[]> = {
  'heilbronn-climbers': [
    { user_id: 1, username: 'alice', avatar_url: null, role: 'OWNER', joined_at: '2026-12-01T10:00:00Z' },
    { user_id: 2, username: 'bob', avatar_url: null, role: 'MEMBER', joined_at: '2026-12-01T12:00:00Z' },
    { user_id: 4, username: 'dave', avatar_url: null, role: 'MEMBER', joined_at: '2026-12-04T09:00:00Z' },
  ],
  'board-game-nights': [
    { user_id: 2, username: 'bob', avatar_url: null, role: 'OWNER', joined_at: '2026-12-02T18:30:00Z' },
    { user_id: 1, username: 'alice', avatar_url: null, role: 'MEMBER', joined_at: '2026-12-02T19:00:00Z' },
  ],
  'retro-synth-circle': [
    { user_id: 3, username: 'carol', avatar_url: null, role: 'OWNER', joined_at: '2026-12-03T08:15:00Z' },
  ],
}
