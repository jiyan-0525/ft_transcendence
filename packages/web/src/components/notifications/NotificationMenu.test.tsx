import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { api } from '@/lib/api'
import { wsClient } from '@/lib/ws'
import NotificationMenu from './NotificationMenu'

const observers: FakeObserver[] = []
class FakeObserver {
  nodes = new Set<Element>()
  constructor(private callback: IntersectionObserverCallback) { observers.push(this) }
  observe = (node: Element) => { this.nodes.add(node) }
  unobserve = (node: Element) => { this.nodes.delete(node) }
  disconnect = vi.fn(() => this.nodes.clear())
  emit(node: Element, visible = true) {
    this.callback([{ target: node, isIntersecting: visible, intersectionRatio: visible ? 1 : 0 } as IntersectionObserverEntry], this as unknown as IntersectionObserver)
  }
}
const rows = [
  { id: 8, actor_username: 'bob', kind: 'post_commented', resource_id: 1, read_at: null, created_at: '2026-12-15T10:00:00Z' },
  { id: 7, actor_username: 'alice', kind: 'article_commented', resource_id: 9, read_at: null, created_at: '2026-12-15T09:00:00Z' },
]
function show() { return render(<MemoryRouter><NotificationMenu /></MemoryRouter>) }
async function expose(id: number, visible = true) {
  let observer!: FakeObserver
  await waitFor(() => {
    const found = [...observers].reverse().find((o) => [...o.nodes].some((node) => (node as HTMLElement).dataset.notificationId === String(id)))
    expect(found).toBeDefined()
    observer = found!
  })
  const node = [...observer.nodes].find((item) => (item as HTMLElement).dataset.notificationId === String(id))!
  act(() => observer.emit(node, visible))
}
beforeEach(() => {
  vi.restoreAllMocks()
  observers.length = 0
  vi.stubGlobal('IntersectionObserver', FakeObserver)
  vi.spyOn(document, 'hidden', 'get').mockReturnValue(false)
})
afterEach(() => { vi.unstubAllGlobals() })

it('shows a numeric badge while closed and acknowledges only rows actually observed', async () => {
  let unread = 3 // Includes an unloaded notification.
  vi.spyOn(api, 'get').mockImplementation(async <T,>(path: string) =>
    (path.includes('unread-count') ? { unread_count: unread } : rows) as T)
  const post = vi.spyOn(api, 'post').mockImplementation(async <T,>() => {
    unread = 2
    return { read_ids: [8], unread_count: unread } as T
  })
  show()
  const trigger = await screen.findByRole('button', { name: 'Notifications, 3 unread' })
  expect(screen.getByTestId('notification-unread-badge')).toHaveTextContent('3')
  expect(post).not.toHaveBeenCalled()
  fireEvent.click(trigger)
  await screen.findByText('bob commented on your post')
  expect(screen.queryByRole('button', { name: 'Mark read' })).not.toBeInTheDocument()
  expect(post).not.toHaveBeenCalled()
  await expose(8)
  await waitFor(() => expect(post).toHaveBeenCalledWith('/notifications/read', { ids: [8] }))
  await screen.findByRole('button', { name: 'Notifications, 2 unread' })
  expect(document.querySelector('[data-notification-id="7"]')).toHaveAttribute('data-unread', 'true')
  expect(document.querySelector('[data-notification-id="8"]')).toHaveAttribute('data-unread', 'false')
  expect(screen.getByRole('link', { name: /alice commented on your article/ })).toHaveAttribute('href', '/blog/9#comments')
})

it('cancels queued reads on close and returns focus on Escape', async () => {
  vi.spyOn(api, 'get').mockImplementation(async <T,>(path: string) => (path.includes('unread-count') ? { unread_count: 2 } : rows) as T)
  const post = vi.spyOn(api, 'post')
  show()
  fireEvent.click(await screen.findByRole('button', { name: 'Notifications, 2 unread' }))
  await screen.findByText('bob commented on your post')
  await expose(8)
  fireEvent.keyDown(document, { key: 'Escape' })
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Notifications, 2 unread' })).toHaveFocus()
  await act(async () => { await new Promise((resolve) => setTimeout(resolve, 100)) })
  expect(post).not.toHaveBeenCalled()
})

it('does not acknowledge rows while the browser tab is hidden', async () => {
  const hidden = vi.spyOn(document, 'hidden', 'get').mockReturnValue(false)
  vi.spyOn(api, 'get').mockImplementation(async <T,>(path: string) => (path.includes('unread-count') ? { unread_count: 2 } : rows) as T)
  const post = vi.spyOn(api, 'post').mockResolvedValue({ read_ids: [8], unread_count: 1 })
  show()
  fireEvent.click(await screen.findByRole('button', { name: 'Notifications, 2 unread' }))
  await screen.findByText('bob commented on your post')
  hidden.mockReturnValue(true)
  await expose(8)
  await act(async () => { await new Promise((resolve) => setTimeout(resolve, 100)) })
  expect(post).not.toHaveBeenCalled()
  hidden.mockReturnValue(false)
  fireEvent(document, new Event('visibilitychange'))
  await expose(8)
  await waitFor(() => expect(post).toHaveBeenCalledWith('/notifications/read', { ids: [8] }))
})

it('keeps the badge on acknowledgement failure and retries when requested', async () => {
  vi.spyOn(api, 'get').mockImplementation(async <T,>(path: string) => (path.includes('unread-count') ? { unread_count: 2 } : rows) as T)
  const post = vi.spyOn(api, 'post').mockRejectedValueOnce(new Error('offline')).mockResolvedValueOnce({ read_ids: [8], unread_count: 1 })
  show()
  fireEvent.click(await screen.findByRole('button', { name: 'Notifications, 2 unread' }))
  await screen.findByText('bob commented on your post')
  await expose(8)
  expect(await screen.findByRole('alert')).toHaveTextContent('Could not mark visible notifications as read')
  expect(screen.getByTestId('notification-unread-badge')).toHaveTextContent('2')
  fireEvent.click(screen.getByRole('button', { name: 'Retry notifications' }))
  await expose(8)
  await waitFor(() => expect(post).toHaveBeenCalledTimes(2))
})

it('updates on incoming notifications without opening the dropdown and cleans up subscriptions', async () => {
  let count = 0
  vi.spyOn(api, 'get').mockImplementation(async <T,>() => ({ unread_count: count }) as T)
  const handlers = new Map<string, () => void>()
  const offs: ReturnType<typeof vi.fn>[] = []
  vi.spyOn(wsClient, 'on').mockImplementation((type, callback) => {
    handlers.set(type, callback as () => void)
    const off = vi.fn(); offs.push(off); return off
  })
  const view = show()
  await screen.findByRole('button', { name: 'Notifications' })
  count = 142
  await act(async () => { handlers.get('notification:new')?.() })
  expect(await screen.findByRole('button', { name: 'Notifications, 142 unread' })).toBeInTheDocument()
  expect(screen.getByTestId('notification-unread-badge')).toHaveTextContent('99+')
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  view.unmount()
  offs.forEach((off) => expect(off).toHaveBeenCalledTimes(1))
})

it('loads older rows without automatically reading them', async () => {
  const first = Array.from({ length: 20 }, (_, i) => ({ ...rows[0], id: 100 - i }))
  const get = vi.spyOn(api, 'get').mockImplementation(async <T,>(path: string) =>
    (path.includes('unread-count') ? { unread_count: 21 } : path.includes('before=81') ? [{ ...rows[1], id: 80 }] : first) as T)
  const post = vi.spyOn(api, 'post')
  show()
  fireEvent.click(await screen.findByRole('button', { name: 'Notifications, 21 unread' }))
  fireEvent.click(await screen.findByRole('button', { name: 'Load older notifications' }))
  await screen.findByText('alice commented on your article')
  expect(get).toHaveBeenCalledWith('/notifications?limit=20&before=81')
  expect(post).not.toHaveBeenCalled()
})
