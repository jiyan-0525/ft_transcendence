import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import * as communitiesApi from '@/lib/communities'
import type { Community } from '@/types/communities'
import CommunitiesPage from './CommunitiesPage'

vi.mock('@/lib/communities', () => ({
  listCommunities: vi.fn(),
  createCommunity: vi.fn(),
  getCommunity: vi.fn(),
  joinCommunity: vi.fn(),
  leaveCommunity: vi.fn(),
}))

const community = (id: number, name: string, viewer_role: Community['viewer_role'] = null): Community => ({
  id,
  owner_id: 7,
  owner_username: 'julie',
  name,
  slug: `${name.toLowerCase().replace(/\s+/g, '-')}-${id}`,
  description: `${name} description`,
  visibility: 'PUBLIC',
  member_count: 3,
  viewer_role,
  created_at: '2026-12-11T12:00:00Z',
})

const page = (items: Community[], has_more = false, total = items.length) => ({
  items,
  total,
  page: 1,
  limit: 20,
  has_more,
})

function renderPage() {
  render(
    <MemoryRouter>
      <CommunitiesPage />
    </MemoryRouter>,
  )
}

describe('CommunitiesPage search and filters', () => {
  beforeEach(() => {
    vi.resetAllMocks()
  })

  it('loads all communities, newest first, by default', async () => {
    vi.mocked(communitiesApi.listCommunities).mockResolvedValue(page([community(1, 'Board Games')]))
    renderPage()

    expect(await screen.findByText('Board Games')).toBeInTheDocument()
    expect(communitiesApi.listCommunities).toHaveBeenCalledWith({
      q: undefined,
      scope: 'all',
      sort: 'newest',
      page: 1,
      limit: 20,
    })
    expect(screen.getByText('1 community')).toBeInTheDocument()
  })

  it('searches by name or ID and can clear the search', async () => {
    vi.mocked(communitiesApi.listCommunities)
      .mockResolvedValueOnce(page([community(1, 'Board Games'), community(12, 'Chess')]))
      .mockResolvedValueOnce(page([community(12, 'Chess')]))
      .mockResolvedValueOnce(page([community(1, 'Board Games'), community(12, 'Chess')]))
    renderPage()

    await screen.findByText('Board Games')
    fireEvent.change(screen.getByLabelText('Search communities'), { target: { value: ' 12 ' } })
    fireEvent.click(screen.getByRole('button', { name: 'Search' }))

    await waitFor(() => expect(screen.queryByText('Board Games')).not.toBeInTheDocument())
    expect(communitiesApi.listCommunities).toHaveBeenLastCalledWith(expect.objectContaining({ q: '12', page: 1 }))
    expect(screen.getByText('1 community matching “12”')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Clear' }))
    expect(await screen.findByText('Board Games')).toBeInTheDocument()
    expect(communitiesApi.listCommunities).toHaveBeenLastCalledWith(expect.objectContaining({ q: undefined }))
  })

  it('shows a clear message when the search finds nothing', async () => {
    vi.mocked(communitiesApi.listCommunities)
      .mockResolvedValueOnce(page([community(1, 'Board Games')]))
      .mockResolvedValueOnce(page([]))
    renderPage()

    await screen.findByText('Board Games')
    fireEvent.change(screen.getByLabelText('Search communities'), { target: { value: 'zzz' } })
    fireEvent.click(screen.getByRole('button', { name: 'Search' }))
    expect(await screen.findByText('No matching communities')).toBeInTheDocument()
  })

  it('filters by joined and owned communities, and sorts by name', async () => {
    vi.mocked(communitiesApi.listCommunities).mockResolvedValue(page([]))
    renderPage()

    await screen.findByText('No communities yet')
    fireEvent.click(screen.getByRole('button', { name: 'Joined by me' }))
    expect(await screen.findByText("You haven't joined any communities yet")).toBeInTheDocument()
    expect(communitiesApi.listCommunities).toHaveBeenLastCalledWith(expect.objectContaining({ scope: 'joined' }))

    fireEvent.click(screen.getByRole('button', { name: 'Owned by me' }))
    expect(await screen.findByText("You don't own any communities yet")).toBeInTheDocument()

    fireEvent.change(screen.getByRole('combobox'), { target: { value: 'name' } })
    await waitFor(() =>
      expect(communitiesApi.listCommunities).toHaveBeenLastCalledWith(
        expect.objectContaining({ scope: 'owned', sort: 'name', page: 1 }),
      ),
    )
  })

  it('loads more communities without repeating cards', async () => {
    vi.mocked(communitiesApi.listCommunities)
      .mockResolvedValueOnce(page([community(3, 'Alpha'), community(2, 'Beta')], true, 3))
      .mockResolvedValueOnce({ ...page([community(2, 'Beta'), community(1, 'Gamma')], false, 3), page: 2 })
    renderPage()

    await screen.findByText('Alpha')
    fireEvent.click(screen.getByRole('button', { name: 'Load more communities' }))
    expect(await screen.findByText('Gamma')).toBeInTheDocument()
    expect(screen.getAllByText('Beta')).toHaveLength(1)
    expect(communitiesApi.listCommunities).toHaveBeenLastCalledWith(expect.objectContaining({ page: 2 }))
    expect(screen.queryByRole('button', { name: 'Load more communities' })).not.toBeInTheDocument()
  })

  it('removes a left community from the "Joined by me" list', async () => {
    vi.mocked(communitiesApi.listCommunities)
      .mockResolvedValueOnce(page([community(1, 'Board Games', 'MEMBER')]))
      .mockResolvedValueOnce(page([community(1, 'Board Games', 'MEMBER')]))
    vi.mocked(communitiesApi.leaveCommunity).mockResolvedValue(undefined)
    vi.mocked(communitiesApi.getCommunity).mockResolvedValue(community(1, 'Board Games', null))
    renderPage()

    await screen.findByText('Board Games')
    fireEvent.click(screen.getByRole('button', { name: 'Joined by me' }))
    await waitFor(() =>
      expect(communitiesApi.listCommunities).toHaveBeenLastCalledWith(expect.objectContaining({ scope: 'joined' })),
    )
    fireEvent.click(await screen.findByRole('button', { name: 'Joined' }))

    await waitFor(() => expect(screen.queryByText('Board Games')).not.toBeInTheDocument())
    expect(communitiesApi.leaveCommunity).toHaveBeenCalledWith('board-games-1')
  })
})