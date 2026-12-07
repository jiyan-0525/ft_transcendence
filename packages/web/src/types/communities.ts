// Proposed community DTOs for D. Pending D's confirmation and the D03 (visibility) and D07 (membership) decisions in docs/product-v1.md.

export type CommunityRole = 'OWNER' | 'MEMBER'

export type CommunityVisibility = 'PUBLIC' | 'PRIVATE'

export type Community = {
  id: number
  owner_id: number
  owner_username: string
  name: string
  slug: string
  description: string
  visibility: CommunityVisibility
  member_count: number
  viewer_role: CommunityRole | null
  created_at: string
}

export type CommunityMember = {
  user_id: number
  username: string
  avatar_url: string | null
  role: CommunityRole
  joined_at: string
}
