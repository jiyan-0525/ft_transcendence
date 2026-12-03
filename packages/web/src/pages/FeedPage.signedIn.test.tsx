import { beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { api } from '@/lib/api'
import { useAuthStore } from '@/stores/auth'
import FeedPage from './FeedPage'

vi.mock('@/lib/auth', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/lib/auth')>()),
  useMocks: false,
}))

vi.mock('@/lib/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/lib/api')>()),
  api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), delete: vi.fn() },
}))

const alicePost = {
  id: 1,
  author_username: 'alice',
  body: 'Hello feed',
  image_url: null,
  like_count: 0,
  liked_by_me: false,
}

const bobPost = { ...alicePost, id: 2, author_username: 'bob', body: 'Bob says hi' }

function mockFeed(posts: unknown[], comments: unknown[] = []) {
  vi.mocked(api.get).mockImplementation((async (path: string) =>
    path.endsWith('/comments') ? comments : posts) as never)
}

beforeEach(() => {
  vi.clearAllMocks()
  URL.createObjectURL = vi.fn(() => 'blob:preview')
  URL.revokeObjectURL = vi.fn()
  useAuthStore.setState({
    status: 'authenticated',
    user: {
      id: 1,
      email: 'alice@example.com',
      username: 'alice',
      role: 'USER',
      isActive: true,
      createdAt: new Date('2026-12-01T00:00:00Z'),
    },
    avatarUrl: null,
  })
})

describe('FeedPage when signed in', () => {
  it('toggles a like and shows the new count', async () => {
    mockFeed([alicePost])
    vi.mocked(api.put).mockResolvedValue({ ...alicePost, like_count: 1, liked_by_me: true } as never)
    render(<FeedPage />)
    const user = userEvent.setup()

    await user.click(await screen.findByRole('button', { name: 'Like' }))

    expect(api.put).toHaveBeenCalledWith('/posts/1/like')
    const liked = await screen.findByRole('button', { name: 'Unlike' })
    expect(liked).toHaveAttribute('aria-pressed', 'true')
    expect(liked).toHaveTextContent('1')
  })

  it('publishes a photo with its caption', async () => {
    mockFeed([])
    vi.mocked(api.post).mockResolvedValue({
      ...alicePost,
      id: 3,
      body: 'Sunset',
      image_url: '/api/posts/3/image',
    } as never)
    render(<FeedPage />)
    const user = userEvent.setup()

    await user.upload(
      await screen.findByLabelText('Add a photo'),
      new File(['x'], 'sunset.jpg', { type: 'image/jpeg' }),
    )
    expect(screen.getByText('Describe your photo')).toBeInTheDocument()
    await user.type(screen.getByLabelText('Photo caption'), 'Sunset')
    await user.click(screen.getByRole('button', { name: 'Upload photo' }))

    expect(api.post).toHaveBeenCalledWith('/posts/photo', expect.any(FormData))
    const form = vi.mocked(api.post).mock.calls[0]?.[1] as FormData
    expect(form.get('body')).toBe('Sunset')
    expect(form.get('file')).toBeInstanceOf(File)
    expect(await screen.findByText('Sunset')).toBeInTheDocument()
    expect(screen.queryByText('Describe your photo')).not.toBeInTheDocument()
  })

  it('cancelling a selected photo returns to the text composer', async () => {
    mockFeed([])
    render(<FeedPage />)
    const user = userEvent.setup()

    await user.upload(
      await screen.findByLabelText('Add a photo'),
      new File(['x'], 'sunset.jpg', { type: 'image/jpeg' }),
    )
    await user.click(screen.getByRole('button', { name: 'Cancel' }))

    expect(screen.queryByText('Describe your photo')).not.toBeInTheDocument()
    expect(screen.getByLabelText('Write a post')).toBeInTheDocument()
    expect(api.post).not.toHaveBeenCalled()
  })

  it('deletes your own post after confirmation', async () => {
    mockFeed([alicePost])
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    vi.mocked(api.delete).mockResolvedValue(undefined as never)
    render(<FeedPage />)
    const user = userEvent.setup()

    await user.click(await screen.findByRole('button', { name: 'Delete' }))

    expect(api.delete).toHaveBeenCalledWith('/posts/1')
    await waitFor(() => expect(screen.queryByText('Hello feed')).not.toBeInTheDocument())
  })

  it('does not offer delete on someone else’s post', async () => {
    mockFeed([bobPost])
    render(<FeedPage />)

    expect(await screen.findByText('Bob says hi')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Delete' })).not.toBeInTheDocument()
  })

  it('loads comments and adds a new one', async () => {
    mockFeed([alicePost], [
      { id: 10, post_id: 1, author_username: 'bob', body: 'Nice!', created_at: '2026-12-01T00:00:00Z' },
    ])
    vi.mocked(api.post).mockResolvedValue({
      id: 11, post_id: 1, author_username: 'alice', body: 'Thanks', created_at: '2026-12-01T00:00:01Z',
    } as never)
    render(<FeedPage />)
    const user = userEvent.setup()

    await user.click(await screen.findByRole('button', { name: 'Comments' }))
    expect(await screen.findByText('Nice!')).toBeInTheDocument()

    await user.type(screen.getByLabelText('Write a comment'), 'Thanks')
    await user.click(screen.getByRole('button', { name: 'Comment' }))

    expect(api.post).toHaveBeenCalledWith('/posts/1/comments', { body: 'Thanks' })
    expect(await screen.findByText('Thanks')).toBeInTheDocument()
  })
})
