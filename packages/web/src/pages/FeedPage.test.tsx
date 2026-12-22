import { describe, expect, it, vi, beforeEach } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import * as communitiesApi from '@/lib/communities'
import { useAuthStore } from '@/stores/auth'
import { api } from '@/lib/api'
import FeedPage from './FeedPage'

vi.mock('@/lib/auth', () => ({
  useMocks: false,
}))

vi.mock('@/lib/api', () => ({
  api: {
    get: vi.fn(),
    post: vi.fn(),
    delete: vi.fn(),
  },
}))

vi.mock('@/lib/communities', () => ({
  listCommunities: vi.fn(),
  joinCommunity: vi.fn(),
  leaveCommunity: vi.fn(),
}))

const mockCommunity = {
  id: 1,
  slug: 'heilbronn-climbers',
  name: 'Heilbronn Climbers',
  description: 'Indoor and outdoor climbing.',
  visibility: 'PUBLIC' as const,
  owner_id: 2,
  owner_username: 'alex',
  member_count: 10,
  viewer_role: null as 'OWNER' | 'MEMBER' | null,
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
}

describe('FeedPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    useAuthStore.setState({ status: 'anonymous', user: null })
    vi.mocked(api.get).mockResolvedValue([])
  })

  it('renders the feed hero heading', () => {
    render(<FeedPage />)

    expect(
      screen.getByRole('heading', { name: /your community, in one place/i }),
    ).toBeInTheDocument()
  })

  it('shows the honest empty state instead of preview posts', () => {
    render(<FeedPage />)

    expect(screen.getByText(/no posts yet/i)).toBeInTheDocument()
  })

  it('loads suggested communities and joins via communities API when authenticated', async () => {
    useAuthStore.setState({
      status: 'authenticated',
      user: { id: 1, username: 'alice', email: 'alice@example.com', role: 'USER' } as never,
    })
    vi.mocked(communitiesApi.listCommunities)
      .mockResolvedValueOnce({ items: [mockCommunity], total: 1, page: 1, limit: 3, has_more: false })
      .mockResolvedValueOnce({
        items: [{ ...mockCommunity, viewer_role: 'MEMBER', member_count: 11 }],
        total: 1,
        page: 1,
        limit: 3,
        has_more: false,
      })
    vi.mocked(communitiesApi.joinCommunity).mockResolvedValue({
      ...mockCommunity,
      viewer_role: 'MEMBER',
      member_count: 11,
    })

    render(<FeedPage />)

    expect(await screen.findByText('Heilbronn Climbers')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Join' }))

    await waitFor(() => {
      expect(communitiesApi.joinCommunity).toHaveBeenCalledWith('heilbronn-climbers')
    })
    expect(await screen.findByRole('button', { name: 'Joined' })).toBeInTheDocument()
  })

  it('shows an inline error when joining a suggested community fails', async () => {
    useAuthStore.setState({
      status: 'authenticated',
      user: { id: 1, username: 'alice', email: 'alice@example.com', role: 'USER' } as never,
    })
    vi.mocked(communitiesApi.listCommunities).mockResolvedValueOnce({
      items: [mockCommunity],
      total: 1,
      page: 1,
      limit: 3,
      has_more: false,
    })
    vi.mocked(communitiesApi.joinCommunity).mockRejectedValueOnce(new Error('Network error'))

    render(<FeedPage />)

    expect(await screen.findByText('Heilbronn Climbers')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Join' }))

    expect(
      await screen.findByRole('alert'),
    ).toHaveTextContent(/could not update community membership/i)
  })
})
