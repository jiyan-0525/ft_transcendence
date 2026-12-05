import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { api } from '@/lib/api'
import { useAuthStore } from '@/stores/auth'
import { useChatStore } from '@/stores/chat'
import ChatMenu from './ChatMenu'

vi.mock('@/lib/auth', () => ({ useMocks: false, authClient: {} }))
vi.mock('@/lib/ws', () => ({ wsClient: { on: () => () => {} }, realtimeClient: {} }))
beforeEach(() => {
  useChatStore.getState().close()
  useAuthStore.setState({ status: 'authenticated', user: { id: 1, username: 'alice', email: 'a@example.com', role: 'USER', isActive: true, createdAt: new Date() } })
})
afterEach(() => { vi.useRealTimers(); vi.restoreAllMocks(); useChatStore.getState().close() })
function show() { return render(<MemoryRouter><ChatMenu /></MemoryRouter>) }

it('shows unread red dot, opens conversation in a panel and clears unread after reading', async () => {
  let unread = 2
  vi.spyOn(api, 'get').mockImplementation(async <T,>(path: string) =>
    (path === '/conversations' ? [{ id: 7, other_username: 'bob', unread_count: unread }] : [{ id: 8, sender_id: 2, body: 'Hello Alice' }]) as T)
  const post = vi.spyOn(api, 'post').mockImplementation(async <T,>() => { unread = 0; return undefined as T })
  show()
  const icon = await screen.findByRole('button', { name: 'Messages, 2 unread' })
  expect(screen.getByTestId('chat-unread-dot')).toBeInTheDocument()
  fireEvent.click(icon)
  fireEvent.click(await screen.findByRole('button', { name: 'bob (2 unread)' }))
  expect(await screen.findByText('Hello Alice')).toBeInTheDocument()
  expect(post).toHaveBeenCalledWith('/conversations/7/read')
  await waitFor(() => expect(screen.queryByTestId('chat-unread-dot')).not.toBeInTheDocument())
  fireEvent.keyDown(document, { key: 'Escape' })
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Messages' })).toHaveFocus()
})

it('refreshes unread automatically while closed and stops polling after unmount', async () => {
  vi.useFakeTimers()
  let unread = 0
  const get = vi.spyOn(api, 'get').mockImplementation(async <T,>() => [{ id: 7, other_username: 'bob', unread_count: unread }] as T)
  const view = show()
  await act(async () => { await Promise.resolve() })
  expect(screen.queryByTestId('chat-unread-dot')).not.toBeInTheDocument()
  unread = 3
  await act(async () => { await vi.advanceTimersByTimeAsync(5000) })
  expect(screen.getByRole('button', { name: 'Messages, 3 unread' })).toBeInTheDocument()
  view.unmount()
  const calls = get.mock.calls.length
  await act(async () => { await vi.advanceTimersByTimeAsync(10000) })
  expect(get).toHaveBeenCalledTimes(calls)
})

it('polling preserves the draft and the same message appears only once', async () => {
  vi.useFakeTimers()
  vi.spyOn(api, 'get').mockImplementation(async <T,>(path: string) =>
    (path === '/conversations' ? [{ id: 7, other_username: 'bob', unread_count: 0 }] : [{ id: 8, sender_id: 2, body: 'Hello Alice' }]) as T)
  vi.spyOn(api, 'post').mockResolvedValue(undefined)
  useChatStore.getState().showConversation(7)
  show()
  await act(async () => { await Promise.resolve() })
  fireEvent.change(screen.getByLabelText('Message'), { target: { value: 'Unsent draft' } })
  await act(async () => { await vi.advanceTimersByTimeAsync(10000) })
  expect(screen.getByLabelText('Message')).toHaveValue('Unsent draft')
  expect(screen.getAllByText('Hello Alice')).toHaveLength(1)
})

it('does not mark messages read while the tab is hidden', async () => {
  vi.useFakeTimers()
  const hidden = vi.spyOn(document, 'hidden', 'get').mockReturnValue(false)
  vi.spyOn(api, 'get').mockImplementation(async <T,>(path: string) =>
    (path === '/conversations' ? [{ id: 7, other_username: 'bob', unread_count: 0 }] : []) as T)
  const post = vi.spyOn(api, 'post').mockResolvedValue(undefined)
  useChatStore.getState().showConversation(7)
  show()
  await act(async () => { await Promise.resolve() })
  const calls = post.mock.calls.length
  hidden.mockReturnValue(true)
  await act(async () => { await vi.advanceTimersByTimeAsync(10000) })
  expect(post).toHaveBeenCalledTimes(calls)
})

it('closes the panel on unmount so another account cannot inherit an open conversation', async () => {
  vi.spyOn(api, 'get').mockImplementation(async <T,>(path: string) =>
    (path === '/conversations' ? [{ id: 7, other_username: 'bob', unread_count: 0 }] : [{ id: 8, sender_id: 2, body: 'Private history' }]) as T)
  vi.spyOn(api, 'post').mockResolvedValue(undefined)
  useChatStore.getState().showConversation(7)
  const view = show()
  expect(await screen.findByText('Private history')).toBeInTheDocument()
  view.unmount()
  expect(useChatStore.getState()).toMatchObject({ open: false, conversationId: null })
})
