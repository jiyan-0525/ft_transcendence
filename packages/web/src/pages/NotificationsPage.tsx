import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '@/lib/api'
import { wsClient } from '@/lib/ws'
import { Button, Card } from '@/components/ui'

type Notification = { id: number; actor_username: string; kind: string; resource_id: number; read_at: string | null }
const text: Record<string, string> = { friend_requested: 'sent you a friend request', friend_accepted: 'accepted your friend request', post_liked: 'liked your post', post_commented: 'commented on your post', article_commented: 'commented on your article' }
export default function NotificationsPage() {
  const [items, setItems] = useState<Notification[]>([])
  const [count, setCount] = useState(0)
  const [refresh, setRefresh] = useState(0)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    let active = true
    setError('')
    void Promise.all([api.get<Notification[]>('/notifications'), api.get<{ unread_count: number }>('/notifications/unread-count')])
      .then(([rows, data]) => { if (active) { setItems(rows); setCount(data.unread_count) } })
      .catch((e: unknown) => { if (active) setError(e instanceof Error ? e.message : 'Could not load notifications.') })
    return () => { active = false }
  }, [refresh])
  // Live updates: refetch over REST on a pushed notification, and on
  // (re)connect to recover anything missed while the socket was closed.
  useEffect(() => {
    const refetch = () => setRefresh((n) => n + 1)
    const offNotification = wsClient.on('notification:new', refetch)
    const offOpen = wsClient.on('open', refetch)
    return () => { offNotification(); offOpen() }
  }, [])
  async function read(id: number) {
    setBusy(true); setError('')
    try { await api.post(`/notifications/${id}/read`); setRefresh((n) => n + 1) }
    catch (e) { setError(e instanceof Error ? e.message : 'Could not mark notification read.') }
    finally { setBusy(false) }
  }
  return <Card className="space-y-4 p-5">
    <h1 className="text-2xl font-bold">Notifications ({count} unread)</h1>
    <Button variant="secondary" disabled={busy} onClick={() => setRefresh((n) => n + 1)}>Refresh notifications</Button>
    {error && <p role="alert">{error}</p>}
    {items.map((n) => <div key={n.id} className="flex flex-wrap items-center gap-3 border-b py-3">
      <Link to={n.kind.startsWith('friend_') ? '/friends' : n.kind === 'article_commented' ? `/blog/${n.resource_id}#comments` : '/'}>{n.actor_username} {text[n.kind] ?? n.kind}</Link>
      {n.read_at ? <span>Read</span> : <Button size="sm" disabled={busy} onClick={() => void read(n.id)}>Mark read</Button>}
    </div>)}
    {!items.length && !error && <p>No notifications yet.</p>}
  </Card>
}
