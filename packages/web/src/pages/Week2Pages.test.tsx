import { afterEach, expect, it, vi } from 'vitest'
import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { api } from '@/lib/api'
import { wsClient } from '@/lib/ws'
import MessagesPage from './MessagesPage'
import NotificationsPage from './NotificationsPage'

vi.mock('@/stores/auth', () => ({ useAuthStore: () => 1 }))
afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals() })

it('loads chat history, marks read and persists a new message through Jinks REST routes', async () => {
  vi.spyOn(api, 'get').mockImplementation(async <T,>(path: string) => {
    if (path === '/conversations') return [{ id: 7, other_username: 'bob', unread_count: 2 }] as T
    if (path === '/friends') return [{ user_id: 2, username: 'bob' }] as T
    return [{ id: 9, sender_id: 2, body: 'Hello Alice' }] as T
  })
  const post = vi.spyOn(api, 'post').mockImplementation(async <T,>(path: string) =>
    path.endsWith('/read') ? undefined as T : { id: 10, sender_id: 1, body: 'Hi Bob' } as T)
  render(<MemoryRouter initialEntries={['/messages/7']}><Routes>
    <Route path="/messages/:conversationId" element={<MessagesPage />} />
  </Routes></MemoryRouter>)
  expect(await screen.findByText('Hello Alice')).toBeInTheDocument()
  expect(post).toHaveBeenCalledWith('/conversations/7/read')
  await userEvent.type(screen.getByLabelText('Message'), 'Hi Bob')
  await userEvent.click(screen.getByRole('button', { name: 'Send' }))
  expect(await screen.findByText('Hi Bob')).toBeInTheDocument()
  expect(post).toHaveBeenCalledWith('/conversations/7/messages', { body: 'Hi Bob' })
})

it('marks a persisted notification read when it becomes visible, without a Mark read button', async () => {
  let callback: IntersectionObserverCallback | undefined
  vi.stubGlobal('IntersectionObserver', class {
    constructor(cb: IntersectionObserverCallback) { callback = cb }
    observe() {} unobserve() {} disconnect() {}
  })
  vi.spyOn(document, 'hidden', 'get').mockReturnValue(false)
  let read = false
  vi.spyOn(api, 'get').mockImplementation(async <T,>(path: string) => path.endsWith('unread-count')
    ? { unread_count: read ? 0 : 1 } as T
    : [{ id: 4, actor_username: 'bob', kind: 'post_commented', resource_id: 8, read_at: read ? 'now' : null }] as T)
  const post = vi.spyOn(api, 'post').mockImplementation(async <T,>() => {
    read = true; return { read_ids: [4], unread_count: 0 } as T
  })
  render(<MemoryRouter><NotificationsPage /></MemoryRouter>)
  expect(await screen.findByText('bob commented on your post')).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Mark read' })).not.toBeInTheDocument()
  await act(async () => callback?.([
    { target: document.querySelector('[data-notification-id="4"]')!, isIntersecting: true, intersectionRatio: 1 } as IntersectionObserverEntry,
  ], {} as IntersectionObserver))
  await waitFor(() => expect(screen.getByRole('heading', { name: 'Notifications (0 unread)' })).toBeInTheDocument())
  expect(post).toHaveBeenCalledWith('/notifications/read', { ids: [4] })
  expect(document.querySelector('[data-notification-id="4"]')).toHaveAttribute('data-unread', 'false')
})

it('refetches notifications on notification:new and on reconnect, and unsubscribes on unmount', async () => {
  let stage = 0
  const rows = [
    [],
    [{ id: 5, actor_username: 'bob', kind: 'post_liked', resource_id: 1, read_at: null }],
    [
      { id: 5, actor_username: 'bob', kind: 'post_liked', resource_id: 1, read_at: null },
      { id: 6, actor_username: 'alice', kind: 'friend_accepted', resource_id: 2, read_at: null },
    ],
  ]
  vi.spyOn(api, 'get').mockImplementation(async <T,>(path: string) => path.endsWith('unread-count')
    ? { unread_count: rows[stage]!.length } as T
    : rows[stage] as T)
  const handlers = new Map<string, () => void>()
  const unsubscribes: ReturnType<typeof vi.fn>[] = []
  const on = vi.spyOn(wsClient, 'on').mockImplementation((event, handler) => {
    handlers.set(event, handler as () => void)
    const off = vi.fn(() => {})
    unsubscribes.push(off)
    return off
  })
  const { unmount } = render(<MemoryRouter><NotificationsPage /></MemoryRouter>)
  expect(await screen.findByText('No notifications yet.')).toBeInTheDocument()
  expect(on).toHaveBeenCalledWith('notification:new', expect.any(Function))
  expect(on).toHaveBeenCalledWith('open', expect.any(Function))

  stage = 1
  await act(async () => { handlers.get('notification:new')?.() })
  expect(await screen.findByText('bob liked your post')).toBeInTheDocument()
  expect(screen.getByRole('heading', { name: 'Notifications (1 unread)' })).toBeInTheDocument()

  stage = 2
  await act(async () => { handlers.get('open')?.() })
  expect(await screen.findByText('alice accepted your friend request')).toBeInTheDocument()
  expect(screen.getByRole('heading', { name: 'Notifications (2 unread)' })).toBeInTheDocument()

  unmount()
  expect(unsubscribes).toHaveLength(2)
  unsubscribes.forEach((off) => expect(off).toHaveBeenCalledTimes(1))
})

it('keeps chat history but disables sending when the API reports friendship was removed',async()=>{
  const { ApiError } = await import('@/lib/api')
  vi.spyOn(api,'get').mockImplementation(async <T,>(path:string)=>
    (path==='/conversations'?[{id:7,other_username:'bob',unread_count:0}]:[{id:9,sender_id:2,body:'Existing history'}]) as T)
  vi.spyOn(api,'post').mockImplementation(async <T,>(path:string)=>{
    if(path.endsWith('/read')) return undefined as T
    throw new ApiError({status:403,code:'FORBIDDEN',message:'You can only message your friends.'})
  })
  render(<MemoryRouter initialEntries={['/messages/7']}><Routes><Route path="/messages/:conversationId" element={<MessagesPage/>}/></Routes></MemoryRouter>)
  await screen.findByText('Existing history')
  await userEvent.type(screen.getByLabelText('Message'),'Hello')
  await userEvent.click(screen.getByRole('button',{name:'Send'}))
  expect(await screen.findByText('You can only message your friends.')).toBeInTheDocument()
  expect(screen.getByLabelText('Message')).toBeDisabled()
  expect(screen.getByText('Existing history')).toBeInTheDocument()
})
