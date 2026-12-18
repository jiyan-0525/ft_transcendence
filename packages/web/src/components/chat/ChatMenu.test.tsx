import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { api, ApiError } from '@/lib/api'
import { wsClient } from '@/lib/ws'
import type { ChatMessage } from '@/lib/chatMessages'
import { useAuthStore } from '@/stores/auth'
import { useChatStore } from '@/stores/chat'
import ChatMenu from './ChatMenu'

vi.mock('@/lib/auth', () => ({ useMocks: false, authClient: {} }))
vi.mock('@/lib/ws', () => ({ wsClient: { on: vi.fn(), send: vi.fn(), connected: true } }))
const handlers = new Map<string, Set<(payload: unknown) => void>>()
let unread: Record<number, number>
let messages: Record<number, ChatMessage[]>
const message = (id: number, conversation: number, body: string, sender = 2): ChatMessage => ({
  id, conversation_id: conversation, sender_id: sender, body, created_at: new Date(1700000000000 + id * 1000).toISOString(),
})
beforeEach(() => {
  vi.restoreAllMocks(); handlers.clear(); useChatStore.getState().reset()
  useAuthStore.setState({ status: 'authenticated', user: { id: 1, username: 'alice', email: 'a@example.com', role: 'USER', isActive: true, createdAt: new Date() } })
  useChatStore.getState().claimViewer(1)
  unread = { 7: 2, 8: 1 }
  messages = { 7: [message(101, 7, 'Hello Alice')], 8: [message(201, 8, 'Hello from Carol', 3)] }
  vi.mocked(wsClient.on).mockImplementation((event, callback) => {
    const listeners = handlers.get(event) ?? new Set(); listeners.add(callback); handlers.set(event, listeners)
    return () => { listeners.delete(callback) }
  })
  vi.mocked(wsClient.send).mockReturnValue(true)
  vi.spyOn(api, 'get').mockImplementation(async <T,>(path: string) => {
    if (path === '/conversations') return [
      { id: 7, other_user_id: 2, other_username: 'Bob', unread_count: unread[7] },
      { id: 8, other_user_id: 3, other_username: 'Carol', unread_count: unread[8] },
    ] as T
    const id = Number(path.split('/')[2]); const before = new URLSearchParams(path.split('?')[1]).get('before')
    return [...messages[id]!].filter((row) => !before || row.id < Number(before)).reverse().slice(0, 50) as T
  })
  vi.spyOn(api, 'post').mockImplementation(async <T,>(path: string) => {
    if (path.endsWith('/read')) unread[Number(path.split('/')[2])] = 0
    return undefined as T
  })
})
afterEach(() => { cleanup(); vi.useRealTimers(); vi.restoreAllMocks(); useChatStore.getState().reset() })
function show() { return render(<MemoryRouter><ChatMenu /></MemoryRouter>) }
function emit(event: string, payload: unknown) { act(() => handlers.get(event)?.forEach((fn) => fn(payload))) }
async function openBob() {
  fireEvent.click(await screen.findByRole('button', { name: 'Messages, 3 unread' }))
  fireEvent.click(await screen.findByRole('button', { name: 'Bob, 2 unread' }))
  await screen.findByText('Hello Alice')
  await waitFor(() => expect(api.post).toHaveBeenCalledWith('/conversations/7/read'))
}

it('opens a right-side accessible drawer, numeric badge and restores focus on Escape', async () => {
  show(); await openBob()
  expect(screen.getByRole('dialog', { name: 'Messages' })).toHaveAttribute('aria-modal', 'true')
  expect(screen.getByRole('tab', { name: 'Bob' })).toHaveAttribute('aria-selected', 'true')
  expect(document.body.style.overflow).toBe('hidden')
  fireEvent.keyDown(document, { key: 'Escape' })
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  expect(screen.getByRole('button', { name: /Messages/ })).toHaveFocus()
  expect(document.body.style.overflow).toBe('')
})

it('keeps named tabs, clears drafts on switch, and only reads the selected conversation', async () => {
  show(); await openBob()
  fireEvent.change(screen.getByLabelText('Message'), { target: { value: 'Unsent draft' } })
  fireEvent.click(screen.getByRole('tab', { name: 'Conversations' }))
  fireEvent.click(await screen.findByRole('button', { name: 'Carol, 1 unread' }))
  await screen.findByText('Hello from Carol')
  await waitFor(() => expect(api.post).toHaveBeenCalledWith('/conversations/8/read'))
  expect(screen.getByLabelText('Message')).toHaveValue('')
  fireEvent.click(screen.getByRole('tab', { name: 'Bob' }))
  expect(screen.getByLabelText('Message')).toHaveValue('')
  vi.mocked(api.post).mockClear()
  const row = message(202, 8, 'Inactive tab message', 3); messages[8]!.push(row); unread[8] = 1
  emit('chat:message', { conversationId: 8, message: row })
  await screen.findByRole('tab', { name: 'Carol, 1 unread' })
  expect(api.post).not.toHaveBeenCalledWith('/conversations/8/read')
  fireEvent.click(screen.getByRole('tab', { name: 'Carol, 1 unread' }))
  await screen.findByText('Inactive tab message')
  await waitFor(() => expect(api.post).toHaveBeenCalledWith('/conversations/8/read'))
  fireEvent.click(screen.getByRole('button', { name: 'Close conversation with Bob' }))
  expect(screen.queryByRole('tab', { name: 'Bob' })).not.toBeInTheDocument()
})

it('does not read hidden conversations, then syncs and reads on foreground', async () => {
  const hidden = vi.spyOn(document, 'hidden', 'get').mockReturnValue(true)
  useChatStore.getState().showConversation(7); show()
  await act(async () => { await Promise.resolve() })
  expect(api.post).not.toHaveBeenCalled()
  hidden.mockReturnValue(false); fireEvent(document, new Event('visibilitychange'))
  await screen.findByText('Hello Alice')
  await waitFor(() => expect(api.post).toHaveBeenCalledWith('/conversations/7/read'))
})

it('does not read new messages while scrolled up until jumping to latest', async () => {
  show(); await openBob()
  const log = screen.getByRole('log')
  Object.defineProperties(log, { scrollHeight: { configurable: true, value: 1000 }, clientHeight: { configurable: true, value: 300 } })
  log.scrollTop = 100; fireEvent.scroll(log); vi.mocked(api.post).mockClear()
  const row = message(102, 7, 'New while reading history'); messages[7]!.push(row)
  emit('chat:message', { conversationId: 7, message: row })
  await screen.findByText(row.body)
  await waitFor(() => expect(screen.getByRole('button', { name: 'Jump to latest messages' })).toBeInTheDocument())
  expect(api.post).not.toHaveBeenCalledWith('/conversations/7/read')
  fireEvent.click(screen.getByRole('button', { name: 'Jump to latest messages' }))
  await waitFor(() => expect(api.post).toHaveBeenCalledWith('/conversations/7/read'))
})

it('deduplicates a sent message echoed over the socket and disables sending after 403', async () => {
  show(); await openBob()
  const row = message(102, 7, 'Sent once', 1)
  vi.mocked(api.post).mockImplementation(async <T,>(path: string) => {
    if (path.endsWith('/messages')) { messages[7]!.push(row); emit('chat:message', { conversationId: 7, message: row }); return row as T }
    return undefined as T
  })
  fireEvent.change(screen.getByLabelText('Message'), { target: { value: row.body } })
  fireEvent.click(screen.getByRole('button', { name: 'Send' }))
  await screen.findByText(row.body)
  await waitFor(() => expect(screen.getByLabelText('Message')).toHaveValue(''))
  expect(screen.getAllByText(row.body)).toHaveLength(1)
  vi.mocked(api.post).mockRejectedValue(new ApiError({ status: 403, code: 'FORBIDDEN', message: 'Only friends can send messages.' }))
  fireEvent.change(screen.getByLabelText('Message'), { target: { value: 'Blocked' } })
  fireEvent.click(screen.getByRole('button', { name: 'Send' }))
  await screen.findByRole('alert')
  expect(screen.getByLabelText('Message')).toBeDisabled()
  expect(screen.getByText('Hello Alice')).toBeInTheDocument()
})

it('surfaces a failed read without a retry loop', async () => {
  vi.mocked(api.post).mockRejectedValue(new Error('Offline'))
  useChatStore.getState().showConversation(7); show()
  await screen.findByRole('alert')
  await act(async () => { await Promise.resolve() })
  expect(api.post).toHaveBeenCalledTimes(1)
})

it('updates presence and typing, and clears private caches and listeners on unmount', async () => {
  const view = show(); await openBob()
  emit('presence:update', { userId: 2, online: true }); expect(screen.getAllByText('Online')).toHaveLength(2)
  emit('typing:start', { conversationId: 7, userId: 2 }); expect(screen.getByText('Bob is typing…')).toBeInTheDocument()
  emit('typing:stop', { conversationId: 7, userId: 2 }); expect(screen.queryByText('Bob is typing…')).not.toBeInTheDocument()
  view.unmount()
  expect(useChatStore.getState()).toMatchObject({ open: false, tabs: [], histories: {}, viewerId: null })
  expect([...handlers.values()].every((set) => set.size === 0)).toBe(true)
})

it('ignores a delayed history response after switching conversations', async () => {
  let resolve!: (rows: ChatMessage[]) => void
  const delayed = new Promise<ChatMessage[]>((done) => { resolve = done })
  const original = vi.mocked(api.get).getMockImplementation()!
  vi.mocked(api.get).mockImplementation(<T,>(path: string, options?: Parameters<typeof api.get>[1]) =>
    path === '/conversations/7/messages' ? delayed as Promise<T> : original(path, options) as Promise<T>)
  useChatStore.getState().showConversation(7); show()
  await screen.findByText('Loading messages…')
  fireEvent.click(screen.getByRole('tab', { name: 'Conversations' }))
  fireEvent.click(await screen.findByRole('button', { name: 'Carol, 1 unread' }))
  await screen.findByText('Hello from Carol')
  await act(async () => { resolve(messages[7]!); await delayed })
  expect(screen.queryByText('Hello Alice')).not.toBeInTheDocument()
  expect(useChatStore.getState().histories['7']?.loaded).not.toBe(true)
  expect(api.post).not.toHaveBeenCalledWith('/conversations/7/read')
})

it('refreshes unread while closed and stops polling after unmount', async () => {
  vi.useFakeTimers(); const view = show()
  await act(async () => { await Promise.resolve() })
  expect(screen.getByRole('button', { name: 'Messages, 3 unread' })).toBeInTheDocument()
  unread[7] = 5
  await act(async () => { await vi.advanceTimersByTimeAsync(10000) })
  expect(screen.getByRole('button', { name: 'Messages, 6 unread' })).toBeInTheDocument()
  view.unmount(); const calls = vi.mocked(api.get).mock.calls.length
  await act(async () => { await vi.advanceTimersByTimeAsync(20000) })
  expect(api.get).toHaveBeenCalledTimes(calls)
})
