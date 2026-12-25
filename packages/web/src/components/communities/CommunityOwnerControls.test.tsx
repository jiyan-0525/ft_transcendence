import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { ApiError } from '@/lib/api'
import * as communitiesApi from '@/lib/communities'
import type { Community, CommunityMember } from '@/types/communities'
import { CommunityMembers } from './CommunityMembers'
import { CommunityOwnerPanel } from './CommunityOwnerPanel'

vi.mock('@/lib/communities', () => ({
  getCommunity: vi.fn(),
  listCommunityMembers: vi.fn(),
  removeCommunityMember: vi.fn(),
  transferOwnership: vi.fn(),
  updateCommunity: vi.fn(),
  archiveCommunity: vi.fn(),
}))

const community: Community = {
  id: 12,
  owner_id: 7,
  owner_username: 'julie',
  name: 'Board Games',
  slug: 'board-games-a83c',
  description: 'Weekly board-game discussions.',
  visibility: 'PUBLIC',
  member_count: 2,
  viewer_role: 'OWNER',
  created_at: '2026-12-11T12:00:00Z',
}

const member = (user_id: number, username: string, role: CommunityMember['role']): CommunityMember => ({
  user_id,
  public_id: `SN-${user_id}`,
  username,
  avatar_url: null,
  role,
  joined_at: '2026-12-11T12:05:00Z',
})

const roster = (items: CommunityMember[], has_more = false) => ({
  items,
  total: items.length,
  page: 1,
  limit: 20,
  has_more,
})

function renderMembers(viewerRole: Community['viewer_role'], onCommunityChange = vi.fn()) {
  render(
    <MemoryRouter>
      <CommunityMembers community={{ ...community, viewer_role: viewerRole }} onCommunityChange={onCommunityChange} />
    </MemoryRouter>,
  )
  return onCommunityChange
}

describe('CommunityMembers', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.spyOn(window, 'confirm').mockReturnValue(true)
  })

  it('shows owner actions only for regular members', async () => {
    vi.mocked(communitiesApi.listCommunityMembers).mockResolvedValue(
      roster([member(7, 'julie', 'OWNER'), member(9, 'jinks', 'MEMBER')]),
    )
    renderMembers('OWNER')

    expect(await screen.findByText('jinks')).toBeInTheDocument()
    expect(screen.getAllByRole('button', { name: 'Remove' })).toHaveLength(1)
    expect(screen.getAllByRole('button', { name: 'Make owner' })).toHaveLength(1)
  })

  it('hides owner actions from members', async () => {
    vi.mocked(communitiesApi.listCommunityMembers).mockResolvedValue(
      roster([member(7, 'julie', 'OWNER'), member(9, 'jinks', 'MEMBER')]),
    )
    renderMembers('MEMBER')

    expect(await screen.findByText('jinks')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Remove' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Make owner' })).not.toBeInTheDocument()
  })

  it('removes a member and refreshes the community', async () => {
    vi.mocked(communitiesApi.listCommunityMembers).mockResolvedValue(
      roster([member(7, 'julie', 'OWNER'), member(9, 'jinks', 'MEMBER')]),
    )
    vi.mocked(communitiesApi.removeCommunityMember).mockResolvedValue(undefined)
    vi.mocked(communitiesApi.getCommunity).mockResolvedValue({ ...community, member_count: 1 })
    const onCommunityChange = renderMembers('OWNER')

    fireEvent.click(await screen.findByRole('button', { name: 'Remove' }))
    await waitFor(() => expect(screen.queryByText('jinks')).not.toBeInTheDocument())
    expect(communitiesApi.removeCommunityMember).toHaveBeenCalledWith('board-games-a83c', 9)
    await waitFor(() => expect(onCommunityChange).toHaveBeenCalledWith({ ...community, member_count: 1 }))
  })

  it('transfers ownership and passes the updated community up', async () => {
    vi.mocked(communitiesApi.listCommunityMembers).mockResolvedValue(
      roster([member(7, 'julie', 'OWNER'), member(9, 'jinks', 'MEMBER')]),
    )
    const afterTransfer = { ...community, owner_id: 9, owner_username: 'jinks', viewer_role: 'MEMBER' as const }
    vi.mocked(communitiesApi.transferOwnership).mockResolvedValue(afterTransfer)
    const onCommunityChange = renderMembers('OWNER')

    fireEvent.click(await screen.findByRole('button', { name: 'Make owner' }))
    await waitFor(() => expect(onCommunityChange).toHaveBeenCalledWith(afterTransfer))
    expect(communitiesApi.transferOwnership).toHaveBeenCalledWith('board-games-a83c', 9)
  })

  it('does nothing when the owner cancels the confirmation', async () => {
    vi.mocked(window.confirm).mockReturnValue(false)
    vi.mocked(communitiesApi.listCommunityMembers).mockResolvedValue(
      roster([member(7, 'julie', 'OWNER'), member(9, 'jinks', 'MEMBER')]),
    )
    renderMembers('OWNER')

    fireEvent.click(await screen.findByRole('button', { name: 'Remove' }))
    expect(communitiesApi.removeCommunityMember).not.toHaveBeenCalled()
    expect(screen.getByText('jinks')).toBeInTheDocument()
  })

  it('loads more members', async () => {
    vi.mocked(communitiesApi.listCommunityMembers)
      .mockResolvedValueOnce({ ...roster([member(7, 'julie', 'OWNER')], true), total: 2 })
      .mockResolvedValueOnce({ ...roster([member(9, 'jinks', 'MEMBER')]), page: 2, total: 2 })
    renderMembers('MEMBER')

    fireEvent.click(await screen.findByRole('button', { name: 'Load more members' }))
    expect(await screen.findByText('jinks')).toBeInTheDocument()
    expect(communitiesApi.listCommunityMembers).toHaveBeenLastCalledWith('board-games-a83c', { page: 2, limit: 20 })
  })
})

describe('CommunityOwnerPanel', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.spyOn(window, 'confirm').mockReturnValue(true)
  })

  function renderPanel() {
    const onUpdated = vi.fn()
    const onArchived = vi.fn()
    render(<CommunityOwnerPanel community={community} onUpdated={onUpdated} onArchived={onArchived} />)
    return { onUpdated, onArchived }
  }

  it('edits the name and description', async () => {
    const updated = { ...community, name: 'Board & Card Games', description: 'Now with cards.' }
    vi.mocked(communitiesApi.updateCommunity).mockResolvedValue(updated)
    const { onUpdated } = renderPanel()

    fireEvent.click(screen.getByRole('button', { name: 'Edit community' }))
    fireEvent.change(screen.getByLabelText('Name'), { target: { value: ' Board & Card Games ' } })
    fireEvent.change(screen.getByLabelText('Description'), { target: { value: 'Now with cards.' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save changes' }))

    await waitFor(() => expect(onUpdated).toHaveBeenCalledWith(updated))
    expect(communitiesApi.updateCommunity).toHaveBeenCalledWith('board-games-a83c', {
      name: 'Board & Card Games',
      description: 'Now with cards.',
    })
  })

  it('blocks a name that is too short', () => {
    renderPanel()
    fireEvent.click(screen.getByRole('button', { name: 'Edit community' }))
    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'ab' } })
    expect(screen.getByRole('button', { name: 'Save changes' })).toBeDisabled()
    expect(screen.getByText('The name must be 3 to 80 characters.')).toBeInTheDocument()
  })

  it('archives after confirmation', async () => {
    vi.mocked(communitiesApi.archiveCommunity).mockResolvedValue(undefined)
    const { onArchived } = renderPanel()

    fireEvent.click(screen.getByRole('button', { name: 'Archive community' }))
    await waitFor(() => expect(onArchived).toHaveBeenCalled())
    expect(communitiesApi.archiveCommunity).toHaveBeenCalledWith('board-games-a83c')
  })

  it("shows the server's message when saving fails", async () => {
    vi.mocked(communitiesApi.updateCommunity).mockRejectedValue(
      new ApiError({ code: 'INVALID_PAYLOAD', message: 'Name must be 3-80 characters.', status: 422 }),
    )
    renderPanel()

    fireEvent.click(screen.getByRole('button', { name: 'Edit community' }))
    fireEvent.click(screen.getByRole('button', { name: 'Save changes' }))
    expect(await screen.findByText('Name must be 3-80 characters.')).toBeInTheDocument()
  })
})
