import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { api, ApiError } from '@/lib/api'
import * as communitiesApi from '@/lib/communities'
import type { Community, CommunityPost } from '@/types/communities'
import { CommunityPosts } from './CommunityPosts'

vi.mock('@/lib/communities', () => ({ listCommunityPosts: vi.fn() }))
vi.mock('@/lib/media', () => ({ uploadImage: vi.fn() }))
vi.mock('@/lib/api', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/lib/api')>()
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), delete: vi.fn() } }
})

const community: Community = {
  id: 12,
  owner_id: 7,
  owner_username: 'julie',
  name: 'Board Games',
  slug: 'board-games-a83c',
  description: 'Weekly board-game discussions.',
  visibility: 'PUBLIC',
  member_count: 3,
  viewer_role: 'MEMBER',
  created_at: '2026-12-11T12:00:00Z',
}

const post = (id: number, author: string, body: string): CommunityPost => ({
  id,
  author_username: author,
  body,
  like_count: 0,
  comment_count: 0,
  liked_by_me: false,
  community_id: 12,
})

const page = (items: CommunityPost[], has_more = false) => ({ items, total: items.length, page: 1, limit: 20, has_more })

function renderPosts(viewerRole: Community['viewer_role'], username = 'jinks') {
  return render(
    <MemoryRouter>
      <CommunityPosts community={{ ...community, viewer_role: viewerRole }} currentUsername={username} currentRole="USER" />
    </MemoryRouter>,
  )
}

describe('CommunityPosts', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('asks non-members to join and does not load posts', () => {
    renderPosts(null)
    expect(screen.getByText('Join to see posts')).toBeInTheDocument()
    expect(communitiesApi.listCommunityPosts).not.toHaveBeenCalled()
  })

  it('lists posts and publishes a new one with community_id', async () => {
    vi.mocked(communitiesApi.listCommunityPosts).mockResolvedValue(page([post(1, 'julie', 'Hello members')]))
    vi.mocked(api.post).mockResolvedValue(post(2, 'jinks', 'My first post'))
    renderPosts('MEMBER')

    expect(await screen.findByText('Hello members')).toBeInTheDocument()
    expect(communitiesApi.listCommunityPosts).toHaveBeenCalledWith('board-games-a83c', { page: 1, limit: 20 })
    fireEvent.change(screen.getByLabelText('Write a post in Board Games'), { target: { value: ' My first post ' } })
    fireEvent.click(screen.getByRole('button', { name: 'Post' }))

    expect(await screen.findByText('My first post')).toBeInTheDocument()
    expect(api.post).toHaveBeenCalledWith('/posts', { body: 'My first post', media_ids: [], community_id: 12 })
  })

  it('lets a member delete only their own posts', async () => {
    vi.mocked(communitiesApi.listCommunityPosts).mockResolvedValue(
      page([post(1, 'julie', 'Owner post'), post(2, 'jinks', 'Own post')]),
    )
    renderPosts('MEMBER')
    await screen.findByText('Own post')
    expect(screen.getAllByRole('button', { name: 'Delete' })).toHaveLength(1)
  })

  it('lets the owner delete any post in the community', async () => {
    vi.mocked(communitiesApi.listCommunityPosts).mockResolvedValue(
      page([post(1, 'jinks', 'Member post'), post(2, 'sam', 'Other post')]),
    )
    vi.mocked(api.delete).mockResolvedValue(undefined)
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    renderPosts('OWNER', 'julie')

    await screen.findByText('Member post')
    const buttons = screen.getAllByRole('button', { name: 'Delete' })
    expect(buttons).toHaveLength(2)
    fireEvent.click(buttons[0]!)
    await waitFor(() => expect(screen.queryByText('Member post')).not.toBeInTheDocument())
    expect(api.delete).toHaveBeenCalledWith('/posts/1')
  })

  it('loads the next page without repeating posts', async () => {
    vi.mocked(communitiesApi.listCommunityPosts)
      .mockResolvedValueOnce(page([post(3, 'julie', 'Newest'), post(2, 'julie', 'Middle')], true))
      .mockResolvedValueOnce(page([post(2, 'julie', 'Middle'), post(1, 'julie', 'Oldest')]))
    renderPosts('MEMBER')

    await screen.findByText('Newest')
    fireEvent.click(screen.getByRole('button', { name: 'Load more posts' }))
    expect(await screen.findByText('Oldest')).toBeInTheDocument()
    expect(screen.getAllByText('Middle')).toHaveLength(1)
    expect(screen.queryByRole('button', { name: 'Load more posts' })).not.toBeInTheDocument()
  })

  it("shows the server's message when publishing is refused", async () => {
    vi.mocked(communitiesApi.listCommunityPosts).mockResolvedValue(page([]))
    vi.mocked(api.post).mockRejectedValue(
      new ApiError({ code: 'FORBIDDEN', message: 'Only active members can post here.', status: 403 }),
    )
    renderPosts('MEMBER')

    await screen.findByText('No posts yet')
    fireEvent.change(screen.getByLabelText('Write a post in Board Games'), { target: { value: 'Hi' } })
    fireEvent.click(screen.getByRole('button', { name: 'Post' }))
    expect(await screen.findByText('Only active members can post here.')).toBeInTheDocument()
  })
})
