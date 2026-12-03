import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import {
  getRelationship,
  sendFriendRequest,
} from '@/lib/friends'
import { login, resetMockAuth } from '@/lib/mock/auth'
import { resetMockProfiles } from '@/lib/mock/profile'
import ProfilePage from './ProfilePage'

vi.mock('@/lib/friends', () => ({
  getRelationship: vi.fn(),
  sendFriendRequest: vi.fn(),
  acceptFriendRequest: vi.fn(),
  rejectFriendRequest: vi.fn(),
  removeFriend: vi.fn(),
}))

function renderAt(username: string) {
  render(
    <MemoryRouter initialEntries={[`/profile/${username}`]}>
      <Routes>
        <Route path="/profile/:username" element={<ProfilePage />} />
      </Routes>
    </MemoryRouter>,
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  resetMockAuth()
  resetMockProfiles()
  vi.mocked(getRelationship).mockResolvedValue({ kind: 'none' })
})

describe('ProfilePage', () => {
  it('shows another user without edit controls', async () => {
    renderAt('bob')

    expect(await screen.findByRole('heading', { name: 'bob' })).toBeInTheDocument()
    expect(screen.getByText(/no bio yet/i)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /edit bio/i })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /upload picture/i })).not.toBeInTheDocument()
  })

  it('sends a friend request from another user’s profile', async () => {
    vi.mocked(getRelationship)
      .mockResolvedValueOnce({ kind: 'none' })
      .mockResolvedValueOnce({ kind: 'outgoing' })
    vi.mocked(sendFriendRequest).mockResolvedValue(undefined)
    renderAt('bob')
    const user = userEvent.setup()

    await user.click(await screen.findByRole('button', { name: /add friend/i }))

    expect(sendFriendRequest).toHaveBeenCalledWith(expect.any(Number))
    expect(await screen.findByText(/friend request sent/i)).toBeInTheDocument()
  })

  it('hides friend actions on the signed-in user’s own profile', async () => {
    await login({ email: 'alice@example.com', password: 'Password123456789!' })
    renderAt('alice')

    await screen.findByRole('heading', { name: 'alice' })
    expect(screen.queryByRole('button', { name: /add friend/i })).not.toBeInTheDocument()
    expect(getRelationship).not.toHaveBeenCalled()
  })

  it('lets the signed-in user edit their bio', async () => {
    await login({ email: 'alice@example.com', password: 'Password123456789!' })
    renderAt('alice')
    const user = userEvent.setup()

    await user.click(await screen.findByRole('button', { name: /edit bio/i }))
    await user.type(screen.getByLabelText(/bio/i), 'Photographer and coffee lover.')
    await user.click(screen.getByRole('button', { name: /save bio/i }))

    expect(await screen.findByText('Photographer and coffee lover.')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /save bio/i })).not.toBeInTheDocument()
  })

  it('rejects an avatar that is not an image', async () => {
    await login({ email: 'alice@example.com', password: 'Password123456789!' })
    renderAt('alice')
    await screen.findByRole('heading', { name: 'alice' })

    const input = screen.getByLabelText(/choose a profile picture/i)
    fireEvent.change(input, {
      target: { files: [new File(['hello'], 'notes.txt', { type: 'text/plain' })] },
    })

    expect(await screen.findByText(/use a jpeg, png or webp image/i)).toBeInTheDocument()
  })
})
