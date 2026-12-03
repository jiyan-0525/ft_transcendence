import { ApiError } from '@/lib/api'
import { me as mockMe } from '@/lib/mock/auth'
import type { ProfileResponse } from '@/types/profile'

/**
 * In-memory stand-in for the profile endpoints in
 * docs/handoff/profile-avatar-contract.md.
 *
 * Profiles are created on first read, so any username works in demos. The
 * "current user" comes from the mock auth session, the same way the server
 * derives it from the cookie.
 */
const profiles = new Map<string, ProfileResponse>()
let nextId = 1000

async function currentUsername(): Promise<string | null> {
  try {
    return (await mockMe()).username
  } catch {
    return null
  }
}

function ensureProfile(username: string): ProfileResponse {
  const existing = profiles.get(username)
  if (existing) return existing

  const created: ProfileResponse = {
    id: nextId++,
    username,
    bio: null,
    avatar_url: null,
    created_at: new Date().toISOString(),
    is_me: false,
  }
  profiles.set(username, created)
  return created
}

async function withIsMe(profile: ProfileResponse): Promise<ProfileResponse> {
  return { ...profile, is_me: (await currentUsername()) === profile.username }
}

function requireSignedInProfile(): Promise<ProfileResponse> {
  return currentUsername().then((username) => {
    if (!username) {
      throw new ApiError({
        code: 'UNAUTHENTICATED',
        message: 'You are not signed in.',
        status: 401,
      })
    }
    return ensureProfile(username)
  })
}

export async function getProfile(username: string): Promise<ProfileResponse> {
  return withIsMe(ensureProfile(username))
}

export async function updateBio(bio: string): Promise<ProfileResponse> {
  const profile = await requireSignedInProfile()
  profile.bio = bio.trim() === '' ? null : bio.trim()
  return withIsMe(profile)
}

export async function uploadAvatar(file: File): Promise<ProfileResponse> {
  const profile = await requireSignedInProfile()
  profile.avatar_url = await readAsDataUrl(file)
  return withIsMe(profile)
}

function readAsDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result))
    reader.onerror = () => reject(new Error('Could not read the image.'))
    reader.readAsDataURL(file)
  })
}

export async function deleteAvatar(): Promise<ProfileResponse> {
  const profile = await requireSignedInProfile()
  profile.avatar_url = null
  return withIsMe(profile)
}

/** Clears all mock profiles. Used by tests. */
export function resetMockProfiles(): void {
  profiles.clear()
}
