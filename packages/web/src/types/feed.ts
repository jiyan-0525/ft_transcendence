/** Wire DTOs for the new Feed/Profile API. Existing /posts remains unchanged. */
export type TimelineContentType = 'all' | 'post' | 'article' | 'event' | 'share'

export type PublicUserDto = {
  id: number
  public_id: string
  username: string
  avatar_url: string | null
}

export type TimelinePostDto = {
  id: number
  author_id: number
  author_username: string
  author_avatar_url: string | null
  body: string
  created_at: string
  media: { id: number; url: string; content_type: string }[]
  like_count: number
  liked_by_me: boolean
  comment_count: number
}

export type TargetPreviewDto = {
  type: 'ARTICLE' | 'EVENT'
  id: number
  author: PublicUserDto
  title: string
  summary: string
  url: string
  cover_url: string | null
  status: 'PUBLISHED' | 'SCHEDULED' | 'CANCELLED'
  starts_at: string | null
  ends_at: string | null
  location: string | null
  comment_count: number | null
}

export type TimelineItemDto = {
  key: string
  kind: 'POST' | 'SHARE' | 'ARTICLE' | 'EVENT'
  id: number
  author: PublicUserDto
  created_at: string
  body: string
  post: TimelinePostDto | null
  target: TargetPreviewDto | null
}

export type TimelinePageDto = {
  items: TimelineItemDto[]
  next_cursor: string | null
  has_more: boolean
}

export type ShareInput = {
  target_type: 'ARTICLE' | 'EVENT'
  target_id: number
  body?: string
}

export type ProfileFriendsPageDto = {
  items: (PublicUserDto & { since: string })[]
  total: number
  page: number
  limit: number
  has_more: boolean
}
