import { api } from '@/lib/api'
import { useMocks } from '@/lib/auth'
import { uploadImage } from '@/lib/media'
import { mapProfile } from '@/lib/mappers'
import * as mock from '@/lib/mock/profile'
import type { Profile, ProfileResponse } from '@/types/profile'

/**
 * Profile endpoints from docs/handoff/profile-avatar-contract.md. Components
 * only see the camelCase `Profile`; the mock and the real API share one shape.
 */
export type ProfileClient = {
  get: (username: string) => Promise<Profile>
  updateBio: (bio: string) => Promise<Profile>
  uploadAvatar: (file: File) => Promise<Profile>
  deleteAvatar: () => Promise<Profile>
}

const realClient: ProfileClient = {
  async get(username) {
    return mapProfile(
      await api.get<ProfileResponse>(`/users/${encodeURIComponent(username)}`),
    )
  },

  async updateBio(bio) {
    return mapProfile(await api.patch<ProfileResponse>('/users/me', { bio }))
  },

  async uploadAvatar(file) {
    const image = await uploadImage(file)
    return mapProfile(await api.put<ProfileResponse>('/users/me/avatar', { media_id: image.id }))
  },

  async deleteAvatar() {
    return mapProfile(await api.delete<ProfileResponse>('/users/me/avatar'))
  },
}

const mockClient: ProfileClient = {
  async get(username) {
    return mapProfile(await mock.getProfile(username))
  },

  async updateBio(bio) {
    return mapProfile(await mock.updateBio(bio))
  },

  async uploadAvatar(file) {
    return mapProfile(await mock.uploadAvatar(file))
  },

  async deleteAvatar() {
    return mapProfile(await mock.deleteAvatar())
  },
}

export const profileClient: ProfileClient = useMocks ? mockClient : realClient
