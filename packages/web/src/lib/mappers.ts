import type { UserResponse } from '@/types/api'
import type { User } from '@/types/models'
import type { Profile, ProfileResponse } from '@/types/profile'

export function mapProfile(dto: ProfileResponse): Profile {
  return {
    id: dto.id,
    username: dto.username,
    bio: dto.bio,
    avatarUrl: dto.avatar_url,
    createdAt: new Date(dto.created_at),
    isMe: dto.is_me,
  }
}

/** Convert the snake_case wire shape into the camelCase domain model. */
export function mapUser(dto: UserResponse): User {
  return {
    id: dto.id,
    emailVerified: dto.email_verified ?? false,
    avatarUrl: dto.avatar_url ?? null,
    publicId: dto.public_id ?? null,
    email: dto.email,
    username: dto.username,
    role: dto.role,
    isActive: dto.is_active,
    createdAt: new Date(dto.created_at),
  }
}
