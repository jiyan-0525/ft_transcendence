import { MemoryRouter } from 'react-router-dom'
import { beforeEach, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import BlogPage from './BlogPage'
import { api } from '@/lib/api'
import { useAuthStore } from '@/stores/auth'

const sampleArticle = {
  id: 1,
  slug: 'hello-world',
  author_id: 1,
  author_username: 'alice',
  author_avatar_url: null,
  title: 'Hello World',
  summary: 'Intro summary',
  body_markdown: '# Heading\n\nSome **bold** text',
  tags: ['react'],
  cover_media_id: null,
  cover_url: null,
  is_draft: true,
  published_at: null,
  created_at: '2026-12-06T10:00:00Z',
  updated_at: '2026-12-06T10:00:00Z',
}

beforeEach(() => {
  vi.restoreAllMocks()
  useAuthStore.setState({
    status: 'authenticated',
    user: {
      id: 1,
      username: 'alice',
      email: 'alice@example.com',
      role: 'USER',
      isActive: true,
      createdAt: new Date('2026-12-06T10:00:00Z'),
      avatarUrl: null,
    },
  })
})

it('creates a draft, previews markdown, publishes and deletes an article', async () => {
  vi.spyOn(api, 'get')
    .mockResolvedValueOnce([])
    .mockResolvedValueOnce([sampleArticle])
    .mockResolvedValueOnce([{ ...sampleArticle, is_draft: false }])
  const postSpy = vi.spyOn(api, 'post').mockResolvedValue(sampleArticle)
  const delSpy = vi.spyOn(api, 'delete').mockResolvedValue(undefined as never)
  vi.spyOn(window, 'confirm').mockReturnValue(true)

  render(
    <MemoryRouter>
      <BlogPage />
    </MemoryRouter>,
  )

  await userEvent.click(await screen.findByRole('button', { name: 'New article' }))
  await userEvent.type(screen.getByLabelText(/Title/i), 'Hello World')
  await userEvent.type(
    screen.getByLabelText(/Markdown content/i),
    '# Heading\n\nSome **bold** text',
  )

  expect(screen.getByRole('heading', { level: 1, name: 'Heading' })).toBeInTheDocument()

  await userEvent.click(screen.getByRole('button', { name: 'Save draft' }))
  expect(postSpy).toHaveBeenCalledWith(
    '/articles',
    expect.objectContaining({
      title: 'Hello World',
      publish: false,
    }),
  )

  expect(await screen.findByText('Hello World')).toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'Publish' }))
  expect(postSpy).toHaveBeenCalledWith('/articles/1/publish')

  await userEvent.click(await screen.findByRole('button', { name: 'Delete' }))
  expect(delSpy).toHaveBeenCalledWith('/articles/1')
})

it('shows Save changes instead of Save draft when editing a published article', async () => {
  const publishedArticle = {
    ...sampleArticle,
    is_draft: false,
    published_at: '2026-12-06T12:00:00Z',
  }
  vi.spyOn(api, 'get')
    .mockResolvedValueOnce([publishedArticle])
    .mockResolvedValueOnce([{ ...publishedArticle, title: 'Updated Title' }])
  const patchSpy = vi
    .spyOn(api, 'patch')
    .mockResolvedValue({ ...publishedArticle, title: 'Updated Title' })
  const postSpy = vi.spyOn(api, 'post')

  render(
    <MemoryRouter>
      <BlogPage />
    </MemoryRouter>,
  )

  await userEvent.click(await screen.findByRole('button', { name: 'Edit' }))
  expect(screen.queryByRole('button', { name: 'Save draft' })).not.toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Save changes' })).toBeInTheDocument()

  const titleInput = screen.getByLabelText(/Title/i)
  await userEvent.clear(titleInput)
  await userEvent.type(titleInput, 'Updated Title')
  await userEvent.click(screen.getByRole('button', { name: 'Save changes' }))

  expect(patchSpy).toHaveBeenCalledWith(
    '/articles/1',
    expect.objectContaining({ title: 'Updated Title' }),
  )
  expect(postSpy).not.toHaveBeenCalled()
})
