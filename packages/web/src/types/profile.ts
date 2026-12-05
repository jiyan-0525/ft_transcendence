/**
 * Profile API shapes from docs/handoff/profile-avatar-contract.md.
 *
 * `ProfileResponse` is the wire shape (snake_case). `Profile` is the domain
 * model used by components (camelCase), built in lib/mappers.ts.
 */

export type ProfileResponse = {
  id: number
  username: string
  bio: string | null
  avatar_url: string | null
  created_at: string
  is_me: boolean
}

export type Profile = {
  id: number
  username: string
  bio: string | null
  avatarUrl: string | null
  createdAt: Date
  isMe: boolean
}
