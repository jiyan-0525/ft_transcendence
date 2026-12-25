import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import * as communitiesApi from '@/lib/communities'
import CommunitiesPage from './CommunitiesPage'
import CommunityDetailPage from './CommunityDetailPage'

vi.mock('@/lib/communities', () => ({
  listCommunities: vi.fn(),
  createCommunity: vi.fn(),
  joinCommunity: vi.fn(),
  leaveCommunity: vi.fn(),
  getCommunity: vi.fn(),
  listCommunityMembers: vi.fn(),
  listCommunityPosts: vi.fn().mockResolvedValue({ items: [], total: 0, page: 1, limit: 20, has_more: false }),
}))

const sampleCommunity = {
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

describe('CommunitiesPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('lists communities and joins one', async () => {
    vi.mocked(communitiesApi.listCommunities)
      .mockResolvedValueOnce({ items: [sampleCommunity], total: 1, page: 1, limit: 20, has_more: false })
      .mockResolvedValueOnce({
        items: [{ ...sampleCommunity, viewer_role: 'MEMBER', member_count: 11 }],
        total: 1,
        page: 1,
        limit: 20,
        has_more: false,
      })
    vi.mocked(communitiesApi.joinCommunity).mockResolvedValue({
      ...sampleCommunity,
      viewer_role: 'MEMBER',
      member_count: 11,
    })

    render(
      <MemoryRouter>
        <CommunitiesPage />
      </MemoryRouter>,
    )

    expect(await screen.findByText('Heilbronn Climbers')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Join' }))

    await waitFor(() => {
      expect(communitiesApi.joinCommunity).toHaveBeenCalledWith('heilbronn-climbers')
    })
    expect(await screen.findByRole('button', { name: 'Joined' })).toBeInTheDocument()
  })

  it('creates a new community', async () => {
    vi.mocked(communitiesApi.listCommunities)
      .mockResolvedValueOnce({ items: [], total: 0, page: 1, limit: 20, has_more: false })
      .mockResolvedValueOnce({ items: [sampleCommunity], total: 1, page: 1, limit: 20, has_more: false })
    vi.mocked(communitiesApi.createCommunity).mockResolvedValue(sampleCommunity)

    render(
      <MemoryRouter>
        <CommunitiesPage />
      </MemoryRouter>,
    )

    expect(await screen.findByText(/no communities yet/i)).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Community name'), {
      target: { value: 'Heilbronn Climbers' },
    })
    fireEvent.change(screen.getByLabelText('Community description'), {
      target: { value: 'Indoor and outdoor climbing.' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Create community' }))

    await waitFor(() => {
      expect(communitiesApi.createCommunity).toHaveBeenCalledWith({
        name: 'Heilbronn Climbers',
        description: 'Indoor and outdoor climbing.',
      })
    })
    expect(await screen.findByText('Heilbronn Climbers')).toBeInTheDocument()
  })
})

describe('CommunityDetailPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('renders community details and members', async () => {
    vi.mocked(communitiesApi.getCommunity).mockResolvedValue({
      ...sampleCommunity,
      viewer_role: 'MEMBER',
    })
    vi.mocked(communitiesApi.listCommunityMembers).mockResolvedValue({
      items: [
        {
          user_id: 2,
          public_id: 'u2',
          username: 'alex',
          avatar_url: null,
          role: 'OWNER',
          joined_at: '2026-01-01T00:00:00Z',
        },
      ],
      total: 1,
      page: 1,
      limit: 20,
      has_more: false,
    })

    render(
      <MemoryRouter initialEntries={['/communities/heilbronn-climbers']}>
        <Routes>
          <Route path="/communities/:slug" element={<CommunityDetailPage />} />
        </Routes>
      </MemoryRouter>,
    )

    expect(await screen.findByText('Heilbronn Climbers')).toBeInTheDocument()
    expect(await screen.findByText('alex')).toBeInTheDocument()
    expect(screen.getByText('OWNER')).toBeInTheDocument()
  })

  it('loads non-member community without failing on 403 roster', async () => {
    vi.mocked(communitiesApi.getCommunity).mockResolvedValue({
      ...sampleCommunity,
      viewer_role: null,
    })
    vi.mocked(communitiesApi.listCommunityMembers).mockRejectedValue(new Error('403 Forbidden'))

    render(
      <MemoryRouter initialEntries={['/communities/heilbronn-climbers']}>
        <Routes>
          <Route path="/communities/:slug" element={<CommunityDetailPage />} />
        </Routes>
      </MemoryRouter>,
    )

    expect(await screen.findByText('Heilbronn Climbers')).toBeInTheDocument()
    expect(screen.getByText('Join to see members')).toBeInTheDocument()
    expect(communitiesApi.listCommunityMembers).not.toHaveBeenCalled()
  })
})
