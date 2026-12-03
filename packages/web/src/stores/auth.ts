import { useEffect } from 'react'
import { create } from 'zustand'
import { authClient, useMocks } from '@/lib/auth'
import { profileClient } from '@/lib/profile'
import { realtimeClient as realtime } from '@/lib/ws'
import type { LoginRequest, RegisterRequest } from '@/types/api'
import type { User } from '@/types/models'

/**
 * unknown:       the server has not been asked yet (the page just loaded)
 * authenticated: the server confirmed a session
 * guest:         there is no session, or the check failed
 */
export type AuthStatus = 'unknown' | 'authenticated' | 'guest'

type AuthState = {
  status: AuthStatus
  user: User | null
  /** The signed-in user's avatar. Kept here so the header and profile page agree. */
  avatarUrl: string | null
  restore: () => Promise<void>
  login: (input: LoginRequest) => Promise<void>
  register: (input: RegisterRequest) => Promise<void>
  logout: () => Promise<void>
  setAvatarUrl: (avatarUrl: string | null) => void
}

export const useAuthStore = create<AuthState>()((set) => ({
  status: 'unknown',
  user: null,
  avatarUrl: null,

  async restore() {
    try {
      const user = await authClient.me()
      set({ status: 'authenticated', user })
      startRealtime()
      void loadAvatar(user.username, set)
    } catch {
      // Any failure counts as signed out for now. A broken API must not
      // leave the user stuck on a loading screen.
      set({ status: 'guest', user: null, avatarUrl: null })
    }
  },

  async login(input) {
    const user = await authClient.login(input)
    set({ status: 'authenticated', user })
    startRealtime()
    void loadAvatar(user.username, set)
  },

  // Registration never signs the user in (protocol D10).
  async register(input) {
    await authClient.register(input)
  },

  async logout() {
    realtime.disconnect()
    try {
      await authClient.logout()
    } finally {
      set({ status: 'guest', user: null, avatarUrl: null })
    }
  },

  setAvatarUrl(avatarUrl) {
    set({ avatarUrl })
  },
}))

async function loadAvatar(username: string, set: (state: Partial<AuthState>) => void) {
  try {
    const profile = await profileClient.get(username)
    set({ avatarUrl: profile.avatarUrl })
  } catch {
    // The header falls back to initials; a missing avatar is not an error.
    set({ avatarUrl: null })
  }
}

// Mock mode has no /ws endpoint, so connecting would only retry forever.
function startRealtime() {
  if (!useMocks) realtime.connect()
}

export const selectIsAdmin = (state: AuthState) =>
  state.user?.role === 'ADMIN'

/**
 * Returns the session status and asks the server once, on first use, whether
 * a session exists. Guards call this so a signed-in user never sees the login
 * page flash before the check finishes.
 */
export function useAuthStatus(): AuthStatus {
  const status = useAuthStore((state) => state.status)
  const restore = useAuthStore((state) => state.restore)

  useEffect(() => {
    if (status === 'unknown') void restore()
  }, [status, restore])

  return status
}
