import { useEffect, useRef, useState, type RefObject } from 'react'
import { Link } from 'react-router-dom'
import { api } from '@/lib/api'
import { wsClient } from '@/lib/ws'
import { useChatStore } from '@/stores/chat'
import { Button } from '@/components/ui'
import { NOTIFICATIONS_READ } from './useUnreadNotifications'

type Notification = {
  id: number
  actor_username: string
  kind: string
  resource_id: number
  read_at: string | null
  created_at: string
}
type ReadResult = { read_ids: number[]; unread_count: number }
const PAGE_SIZE = 20
const labels: Record<string, string> = {
  friend_requested: 'sent you a friend request', friend_accepted: 'accepted your friend request',
  post_liked: 'liked your post', post_commented: 'commented on your post',
  article_commented: 'commented on your article',
  event_updated: 'updated an event you registered for', event_cancelled: 'cancelled an event you registered for',
  event_removed: 'removed you from an event', community_joined: 'joined your community',
  community_removed: 'removed you from a community', community_owner_transferred: 'made you a community owner',
  community_archived: 'archived a community',
}

function destination(item: Notification): string {
  if (item.kind.startsWith('friend_')) return '/friends'
  if (item.kind === 'article_commented') return `/blog/${item.resource_id}#comments`
  if (item.kind.startsWith('event_')) return `/events/${item.resource_id}`
  if (item.kind.startsWith('community_')) return '/communities'
  return '/'
}

function mergeRows(current: Notification[], incoming: Notification[]) {
  const byId = new Map(current.map((item) => [item.id, item]))
  let changed = false
  for (const item of incoming) {
    const previous = byId.get(item.id)
    // An older list response must not revert a successful read acknowledgement.
    const readAt = previous?.read_at ?? item.read_at
    if (previous && previous.read_at === readAt && previous.actor_username === item.actor_username
      && previous.kind === item.kind && previous.resource_id === item.resource_id && previous.created_at === item.created_at) continue
    byId.set(item.id, { ...item, read_at: readAt })
    changed = true
  }
  return changed ? [...byId.values()].sort((a, b) => b.id - a.id) : current
}

/** Only observed, visible rows are acknowledged. Hidden rows remain unread. */
function useVisibleReads(
  root: RefObject<HTMLDivElement | null>, items: Notification[], retry: number,
  acknowledge: (result: ReadResult) => void, failed: (message: string) => void, enabled: boolean,
) {
  const acknowledgeRef = useRef(acknowledge)
  const failedRef = useRef(failed)
  useEffect(() => { acknowledgeRef.current = acknowledge; failedRef.current = failed }, [acknowledge, failed])

  useEffect(() => {
    const container = root.current
    if (!container || !enabled) return
    let active = true
    let timer: ReturnType<typeof setTimeout> | undefined
    let pending = false
    const visible = new Set<number>()
    const attempted = new Set<number>()
    const nodes = [...container.querySelectorAll<HTMLElement>('[data-notification-id][data-unread="true"]')]
    function schedule() {
      if (!active || timer || pending || document.hidden) return
      timer = setTimeout(() => { timer = undefined; void flush() }, 75)
    }
    async function flush() {
      if (!active || pending || document.hidden) return
      const ids = [...visible].filter((id) => !attempted.has(id))
      if (!ids.length) return
      ids.forEach((id) => attempted.add(id))
      pending = true
      try {
        const result = await api.post<ReadResult>('/notifications/read', { ids })
        if (active) acknowledgeRef.current(result)
      } catch {
        if (active) failedRef.current('Could not mark visible notifications as read. Please retry.')
      } finally { pending = false; if (active && [...visible].some((id) => !attempted.has(id))) schedule() }
    }

    let observer: IntersectionObserver | undefined
    function measure() {
      if (document.hidden) { visible.clear(); return }
      const clip = container!.getBoundingClientRect()
      for (const node of nodes) {
        const rect = node.getBoundingClientRect()
        const height = Math.min(rect.bottom, clip.bottom, window.innerHeight) - Math.max(rect.top, clip.top, 0)
        const width = Math.min(rect.right, clip.right, window.innerWidth) - Math.max(rect.left, clip.left, 0)
        const id = Number(node.dataset.notificationId)
        if (rect.height > 0 && height >= rect.height / 2 && width > 0) visible.add(id)
        else visible.delete(id)
      }
      schedule()
    }
    function onVisibility() {
      if (document.hidden) { visible.clear(); return }
      if (observer) nodes.forEach((node) => { observer!.unobserve(node); observer!.observe(node) })
      else measure()
    }
    if (typeof IntersectionObserver !== 'undefined') {
      // Viewport root also accounts for clipping by the dropdown's scroll box.
      observer = new IntersectionObserver((entries) => {
        if (!active || document.hidden) return
        for (const entry of entries) {
          const id = Number((entry.target as HTMLElement).dataset.notificationId)
          if (entry.isIntersecting && entry.intersectionRatio >= 0.5) visible.add(id)
          else visible.delete(id)
        }
        schedule()
      }, { threshold: 0.5 })
      nodes.forEach((node) => observer!.observe(node))
    } else {
      container.addEventListener('scroll', measure)
      window.addEventListener('resize', measure)
      document.addEventListener('scroll', measure, true)
      measure()
    }
    document.addEventListener('visibilitychange', onVisibility)
    return () => {
      active = false; if (timer) clearTimeout(timer); observer?.disconnect()
      container.removeEventListener('scroll', measure)
      window.removeEventListener('resize', measure)
      document.removeEventListener('scroll', measure, true)
      document.removeEventListener('visibilitychange', onVisibility)
    }
  }, [root, items, retry, enabled])
}

export default function NotificationInbox({
  onUnreadCountChange, onNavigate, compact = false,
}: { onUnreadCountChange: (count: number) => void; onNavigate?: () => void; compact?: boolean }) {
  const chatOpen = useChatStore((state) => state.open)
  const [items, setItems] = useState<Notification[]>([])
  const [loading, setLoading] = useState(true)
  const [loadingMore, setLoadingMore] = useState(false)
  const [hasMore, setHasMore] = useState(false)
  const [before, setBefore] = useState<number | null>(null)
  const [error, setError] = useState('')
  const [retry, setRetry] = useState(0)
  const root = useRef<HTMLDivElement>(null)
  const active = useRef(false)
  const initialized = useRef(false)
  const readVersion = useRef(0)

  useEffect(() => {
    active.current = true
    let alive = true
    let pending = false
    let queued = false
    async function refresh() {
      if (document.hidden || !alive) return
      if (pending) { queued = true; return }
      pending = true
      const version = readVersion.current
      try {
        const [rows, count] = await Promise.all([
          api.get<Notification[]>(`/notifications?limit=${PAGE_SIZE}`),
          api.get<{ unread_count: number }>('/notifications/unread-count'),
        ])
        if (!alive) return
        setItems((current) => mergeRows(current, rows))
        if (version === readVersion.current) onUnreadCountChange(count.unread_count)
        else queued = true
        if (!initialized.current) {
          initialized.current = true
          setBefore(rows.at(-1)?.id ?? null)
          setHasMore(rows.length === PAGE_SIZE)
        }
        setError('')
      } catch { if (alive) setError('Could not load notifications.') }
      finally {
        pending = false
        if (alive) {
          setLoading(false)
          if (queued) { queued = false; void refresh() }
        }
      }
    }
    const update = () => { void refresh() }
    update()
    const offNotification = wsClient.on('notification:new', update)
    const offOpen = wsClient.on('open', update)
    window.addEventListener('focus', update)
    document.addEventListener('visibilitychange', update)
    return () => {
      alive = false; active.current = false; offNotification(); offOpen()
      window.removeEventListener('focus', update)
      document.removeEventListener('visibilitychange', update)
    }
  }, [onUnreadCountChange, retry])

  function acknowledge(result: ReadResult) {
    readVersion.current += 1
    const ids = new Set(result.read_ids)
    setItems((current) => current.map((item) => ids.has(item.id)
      ? { ...item, read_at: item.read_at ?? new Date().toISOString() } : item))
    onUnreadCountChange(result.unread_count)
    window.dispatchEvent(new CustomEvent(NOTIFICATIONS_READ, { detail: { unreadCount: result.unread_count } }))
  }
  useVisibleReads(root, items, retry, acknowledge, setError, !chatOpen)

  async function loadMore() {
    if (loadingMore || before === null) return
    setLoadingMore(true)
    try {
      const rows = await api.get<Notification[]>(`/notifications?limit=${PAGE_SIZE}&before=${before}`)
      if (!active.current) return
      setItems((current) => mergeRows(current, rows))
      if (rows.length) setBefore(rows.at(-1)!.id)
      setHasMore(rows.length === PAGE_SIZE)
      setError('')
    } catch { if (active.current) setError('Could not load older notifications.') }
    finally { if (active.current) setLoadingMore(false) }
  }

  return <>
    {error && <div className="space-y-2 border-b border-line p-3">
      <p role="alert" className="text-sm">{error}</p>
      <Button size="sm" variant="secondary" onClick={() => setRetry((value) => value + 1)}>Retry notifications</Button>
    </div>}
    <div ref={root} role="region" tabIndex={0} aria-label="Notification list"
      className={compact ? 'max-h-[min(65vh,28rem)] overflow-y-auto overscroll-contain' : 'max-h-[70vh] overflow-y-auto'}>
      {loading && <p role="status" className="p-4 text-sm text-ink-muted">Loading notifications…</p>}
      {!loading && !items.length && !error && <p className="p-4 text-sm text-ink-muted">No notifications yet.</p>}
      {items.map((item) => <div key={item.id} data-notification-id={item.id} data-unread={item.read_at === null}
        className={`border-b border-line p-4 ${item.read_at ? '' : 'bg-brand/5'}`}>
        <Link to={destination(item)} onClick={onNavigate} className="block text-sm hover:underline">
          <span className={item.read_at ? '' : 'font-semibold'}>{item.actor_username} {labels[item.kind] ?? 'sent you a notification'}</span>
          {!item.read_at && <span className="ml-2 inline-block h-2 w-2 rounded-full bg-danger" aria-label="Unread" />}
        </Link>
        {item.created_at && <time dateTime={item.created_at} className="mt-1 block text-xs text-ink-muted">
          {new Date(item.created_at).toLocaleString()}
        </time>}
      </div>)}
      {hasMore && <div className="p-3"><Button size="sm" variant="secondary" disabled={loadingMore}
        onClick={() => void loadMore()}>{loadingMore ? 'Loading…' : 'Load older notifications'}</Button></div>}
    </div>
  </>
}
