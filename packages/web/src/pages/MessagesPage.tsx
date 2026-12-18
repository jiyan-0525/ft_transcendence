import { useEffect, useId, useRef, useState, type FormEvent } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api, ApiError } from '@/lib/api'
import { useAuthStore } from '@/stores/auth'
import { refreshChatInbox, useChatStore } from '@/stores/chat'
import { Button, Card } from '@/components/ui'

type Conversation = { id: number; other_username: string; unread_count: number }
type Message = { id: number; sender_id: number; body: string }

export default function MessagesPage() {
  const { conversationId } = useParams()
  const drawerOpen = useChatStore((state) => state.open)
  return <MessageView key={conversationId ?? 'list'} conversationId={conversationId} readEnabled={!drawerOpen} />
}

export function MessageView({ conversationId, onSelect, readEnabled = true }: { conversationId: string | undefined; onSelect?: (id: number) => void; readEnabled?: boolean }) {
  const messageInputId = useId()
  const me = useAuthStore((s) => s.user?.id)
  const [conversations, setConversations] = useState<Conversation[]>([])
  const [messages, setMessages] = useState<Message[]>([])
  const [draft, setDraft] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [loaded, setLoaded] = useState(false)
  const [refresh, setRefresh] = useState(0)
  const [older, setOlder] = useState(false)
  const historyLoaded = useRef(false)
  const [actionError, setActionError] = useState('')
  const [blocked, setBlocked] = useState(false)

  useEffect(() => {
    let active = true
    setError('')
    let pending = false
    async function load() {
      if (pending || document.hidden) return
      pending = true
      try {
        const items = await api.get<Conversation[]>('/conversations')
        const history = conversationId ? await api.get<Message[]>(`/conversations/${conversationId}/messages`) : []
        if (!active) return
        if (conversationId && readEnabled && !document.hidden) {
          await api.post(`/conversations/${conversationId}/read`)
          if (active) refreshChatInbox()
        }
        if (!active) return
        setConversations(items.map((c) => readEnabled && String(c.id) === conversationId ? { ...c, unread_count: 0 } : c))
        setMessages((existing) => {
          const byId = new Map([...existing, ...history].map((m) => [m.id, m]))
          return [...byId.values()].sort((a, b) => a.id - b.id)
        })
        if (!historyLoaded.current) { setOlder(history.length === 50); historyLoaded.current = true }
        setLoaded(true); setError('')
      } catch (e) { if (active) setError(e instanceof Error ? e.message : 'Could not load messages.') }
      finally { pending = false }
    }
    void load()
    const update = () => { void load() }
    const timer = window.setInterval(update, 5000)
    window.addEventListener('focus', update)
    document.addEventListener('visibilitychange', update)
    return () => { active = false; window.clearInterval(timer); window.removeEventListener('focus', update); document.removeEventListener('visibilitychange', update) }
  }, [conversationId, refresh, readEnabled])

  async function send(event: FormEvent) {
    event.preventDefault()
    if (!draft.trim() || busy || blocked || !conversationId) return
    setBusy(true); setActionError('')
    try {
      const msg = await api.post<Message>(`/conversations/${conversationId}/messages`, { body: draft.trim() })
      setMessages((items) => [...items.filter((m) => m.id !== msg.id), msg]); setDraft(''); refreshChatInbox()
    } catch (e) {
      setActionError(e instanceof Error ? e.message : 'Could not send message.')
      if (e instanceof ApiError && e.status === 403) setBlocked(true)
    }
    finally { setBusy(false) }
  }

  async function loadOlder() {
    if (!messages.length || busy) return
    setBusy(true); setActionError('')
    try {
      const history = await api.get<Message[]>(`/conversations/${conversationId}/messages?before=${messages[0]!.id}`)
      setMessages((items) => [...history.reverse(), ...items]); setOlder(history.length === 50)
    } catch (e) { setActionError(e instanceof Error ? e.message : 'Could not load older messages.') }
    finally { setBusy(false) }
  }

  return <Card className="space-y-4 p-5">
    <h1 className="text-2xl font-bold">Messages</h1>
    <Button variant="secondary" disabled={busy} onClick={() => setRefresh((n) => n + 1)}>Refresh messages</Button>
    {error && <p role="alert">{error}</p>}
    {actionError && <p role="alert">{actionError}</p>}
    <nav aria-label="Conversations" className="flex flex-wrap gap-3">
      {conversations.map((c) => onSelect
        ? <button type="button" key={c.id} onClick={() => onSelect(c.id)}>{c.other_username} ({c.unread_count} unread)</button>
        : <Link key={c.id} to={`/messages/${c.id}`}>{c.other_username} ({c.unread_count} unread)</Link>)}
    </nav>
    {!conversationId && loaded && <p className="text-sm text-ink-muted">Choose a conversation, or start a chat from Friends or a friend’s profile.</p>}
    {conversationId && loaded && <section key={conversationId} aria-label="Message history" className="space-y-3">
      <h2 className="font-semibold">{conversations.find((c) => String(c.id) === conversationId)?.other_username}</h2>
      {older && <Button variant="secondary" disabled={busy} onClick={() => void loadOlder()}>Load older messages</Button>}
      {messages.map((m) => <p key={m.id} className="break-words"><strong>{m.sender_id === me ? 'You' : 'Friend'}:</strong> {m.body}</p>)}
      {messages.length === 0 && <p>No messages yet.</p>}
      <form onSubmit={(e) => void send(e)} className="flex gap-3">
        <label htmlFor={messageInputId} className="sr-only">Message</label>
        <input id={messageInputId} maxLength={2000} value={draft} disabled={busy || blocked} onChange={(e) => setDraft(e.target.value)} className="min-w-0 flex-1 rounded border p-2" />
        <Button type="submit" disabled={busy || blocked || !draft.trim()}>Send</Button>
      </form>
    </section>}
  </Card>
}
