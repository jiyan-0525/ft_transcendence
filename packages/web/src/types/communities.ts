// Community DTOs follow docs/handoff/community-api-contract.md (confirmed
// 2026-12-11): every community is PUBLIC with direct joining, OWNER/MEMBER
// are the only scoped roles, and field names stay snake_case like the wire.

export type CommunityRole = 'OWNER' | 'MEMBER'

/** Only supported value. Explicit PRIVATE is a 422 on the server. */
export type CommunityVisibility = 'PUBLIC'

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
  public_id: string
  username: string
  avatar_url: string | null
  role: CommunityRole
  joined_at: string
}

/** Page envelope shared by the list, roster and community-posts routes. */
export type Page<T> = {
  items: T[]
  total: number
  page: number
  limit: number
  has_more: boolean
}

export type CommunityPage = Page<Community>
export type CommunityMemberPage = Page<CommunityMember>

/** Same post DTO shape as GET /api/posts (see FeedPage). */
export type CommunityPost = {
  id: number
  author_username: string
  body: string
  like_count?: number
  comment_count?: number
  liked_by_me?: boolean
  author_avatar_url?: string | null
  media?: { id: number; url: string; content_type: string }[]
  community_id?: number | null
  created_at?: string
}

export type CommunityPostPage = Page<CommunityPost>

export type CommunityScope = 'all' | 'joined' | 'owned'
export type CommunitySort = 'newest' | 'name'

export type CommunityListFilters = {
  q?: string
  scope?: CommunityScope
  sort?: CommunitySort
  page?: number
  limit?: number
}

export type PageParams = {
  page?: number
  limit?: number
}

export type CreateCommunityInput = {
  name: string
  description: string
  /** Optional; the server defaults to PUBLIC and rejects anything else. */
  visibility?: CommunityVisibility
}

/** Partial edit. There is no visibility field: PATCH visibility is a 422. */
export type UpdateCommunityInput = {
  name?: string
  description?: string
}
