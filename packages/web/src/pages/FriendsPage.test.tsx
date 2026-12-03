import { beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { api, ApiError } from '@/lib/api'
import FriendsPage from './FriendsPage'

vi.mock('@/lib/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/lib/api')>()),
  api: { get: vi.fn(), post: vi.fn(), delete: vi.fn() },
}))

function renderPage() {
  render(
    <MemoryRouter>
      <FriendsPage />
    </MemoryRouter>,
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path === '/friends/requests') return { incoming: [], outgoing: [] }
    if (path === '/friends') return []
    throw new Error(`unexpected GET ${path}`)
  })
  vi.mocked(api.post).mockResolvedValue(undefined)
})

describe('FriendsPage', () => {
  it('sends a friend request by username', async () => {
    renderPage()
    const user = userEvent.setup()
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      if (path === '/users/alice') return { id: 7 }
      if (path === '/friends/requests') return { incoming: [], outgoing: [] }
      if (path === '/friends') return []
      throw new Error(`unexpected GET ${path}`)
    })

    await user.type(await screen.findByLabelText('Username'), 'alice')
    await user.click(screen.getByRole('button', { name: /send request/i }))

    expect(api.get).toHaveBeenCalledWith('/users/alice')
    expect(api.post).toHaveBeenCalledWith('/friends/requests', { user_id: 7 })
  })

  it('shows an error when the username does not exist', async () => {
    renderPage()
    const user = userEvent.setup()
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      if (path === '/users/nobody') {
        throw new ApiError({ code: 'NOT_FOUND', message: 'Not found.', status: 404 })
      }
      if (path === '/friends/requests') return { incoming: [], outgoing: [] }
      if (path === '/friends') return []
      throw new Error(`unexpected GET ${path}`)
    })

    await user.type(await screen.findByLabelText('Username'), 'nobody')
    await user.click(screen.getByRole('button', { name: /send request/i }))

    expect(await screen.findByText('No user named nobody.')).toBeInTheDocument()
    expect(api.post).not.toHaveBeenCalled()
  })
})
