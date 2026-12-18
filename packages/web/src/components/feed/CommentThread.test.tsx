import { beforeEach, expect, it, vi } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { api, ApiError } from '@/lib/api'
import { CommentThread } from './CommentThread'

const comment = (id: number, username = 'alice') => ({
  id, post_id: null, article_id: 7, author_id: 1,
  author_username: username, body: `Comment number ${id}`, created_at: '2026-12-15T10:00:00Z',
})

beforeEach(() => { vi.restoreAllMocks() })

it('keeps the server total instead of replacing it with the first page length', async () => {
  const get = vi.spyOn(api, 'get').mockResolvedValue(Array.from({ length: 50 }, (_, i) => comment(i + 1)))
  render(<CommentThread resource="posts" targetId={7} initialCount={120} />)
  expect(screen.getByRole('button', { name: 'Comments (120)' })).toBeInTheDocument()
  expect(get).not.toHaveBeenCalled()
  await userEvent.click(screen.getByRole('button', { name: 'Comments (120)' }))
  expect(await screen.findByText('Comment number 50')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Hide comments (120)' })).toBeInTheDocument()
})

it('adds and deletes an article comment, updating the count only on success', async () => {
  vi.spyOn(api, 'get').mockResolvedValue([])
  const post = vi.spyOn(api, 'post').mockResolvedValue(comment(1))
  const del = vi.spyOn(api, 'delete').mockResolvedValue(undefined as never)
  vi.spyOn(window, 'confirm').mockReturnValue(true)
  const changed = vi.fn()
  render(<CommentThread resource="articles" targetId={7} initialCount={0} initiallyOpen
    currentUsername="alice" onCountChange={changed} />)
  await screen.findByText('No comments yet.')
  await userEvent.type(screen.getByLabelText('Write a comment'), '  Thanks!  ')
  await userEvent.click(screen.getByRole('button', { name: 'Comment' }))
  expect(post).toHaveBeenCalledWith('/articles/7/comments', { body: 'Thanks!' })
  expect(await screen.findByRole('button', { name: 'Hide comments (1)' })).toBeInTheDocument()
  expect(changed).toHaveBeenLastCalledWith(1)
  await userEvent.click(screen.getByRole('button', { name: 'Delete' }))
  expect(del).toHaveBeenCalledWith('/comments/1')
  expect(await screen.findByRole('button', { name: 'Hide comments (0)' })).toBeInTheDocument()
  expect(changed).toHaveBeenLastCalledWith(0)
})

it('does not skip unloaded comments after adding a new comment', async () => {
  const get = vi.spyOn(api, 'get')
    .mockResolvedValueOnce(Array.from({ length: 50 }, (_, i) => comment(i + 1)))
    .mockResolvedValueOnce([comment(51), comment(52), comment(53)])
  vi.spyOn(api, 'post').mockResolvedValue(comment(53))
  render(<CommentThread resource="articles" targetId={7} initialCount={52} initiallyOpen />)
  await screen.findByText('Comment number 50')
  await userEvent.type(screen.getByLabelText('Write a comment'), 'New comment')
  await userEvent.click(screen.getByRole('button', { name: 'Comment' }))
  await screen.findByText('Comment number 53')
  await userEvent.click(screen.getByRole('button', { name: 'Load more comments' }))
  await screen.findByText('Comment number 51')
  expect(get).toHaveBeenLastCalledWith('/articles/7/comments?after=50')
  expect(screen.getAllByText('Comment number 53')).toHaveLength(1)
})

it('preserves the input and count after a rejected submission', async () => {
  vi.spyOn(api, 'get').mockResolvedValue([])
  vi.spyOn(api, 'post').mockRejectedValue(new ApiError({ code: 'FORBIDDEN', status: 403, message: 'Discussion unavailable.' }))
  render(<CommentThread resource="articles" targetId={7} initialCount={3} initiallyOpen />)
  await screen.findByText('No comments yet.')
  await userEvent.type(screen.getByLabelText('Write a comment'), 'Keep this text')
  await userEvent.click(screen.getByRole('button', { name: 'Comment' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('Discussion unavailable.')
  expect(screen.getByLabelText('Write a comment')).toHaveValue('Keep this text')
  expect(screen.getByRole('button', { name: 'Hide comments (3)' })).toBeInTheDocument()
})

it('supports retrying a failed initial read and lets moderators delete comments', async () => {
  const get = vi.spyOn(api, 'get').mockRejectedValueOnce(new Error('offline')).mockResolvedValueOnce([comment(1, 'bob')])
  render(<CommentThread resource="articles" targetId={7} initialCount={1} initiallyOpen currentRole="MODERATOR" />)
  await userEvent.click(await screen.findByRole('button', { name: 'Retry comments' }))
  expect(await screen.findByText('Comment number 1')).toBeInTheDocument()
  await waitFor(() => expect(screen.getByRole('button', { name: 'Delete' })).toBeEnabled())
  expect(get).toHaveBeenCalledTimes(2)
})
