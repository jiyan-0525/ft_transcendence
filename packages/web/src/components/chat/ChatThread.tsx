import { useEffect, useId, useLayoutEffect, useRef, useState, type FormEvent } from 'react'
import { api, ApiError } from '@/lib/api'
import { wsClient } from '@/lib/ws'
import type { ChatMessage } from '@/lib/chatMessages'
import { useAuthStore } from '@/stores/auth'
import { refreshChatInbox, useChatStore } from '@/stores/chat'
import { Avatar, Button } from '@/components/ui'
import { useChatHistory } from './useChatHistory'

export default function ChatThread({ id }: { id: string }) {
  const me = useAuthStore((state) => state.user?.id)
  const conversation = useChatStore((state) => state.conversations.find((row) => String(row.id) === id))
  const online = useChatStore((state) => conversation ? state.onlineIds.includes(conversation.other_user_id) : false)
  const { history, loading, error, foreground, loadOlder, retry } = useChatHistory(id)
  const [draft, setDraft] = useState('')
  const [sending, setSending] = useState(false)
  const [olderBusy, setOlderBusy] = useState(false)
  const [actionError, setActionError] = useState('')
  const [blocked, setBlocked] = useState(false)
  const [atBottom, setAtBottom] = useState(true)
  const [typing, setTyping] = useState(false)
  const [readRetry, setReadRetry] = useState(0)
  const log = useRef<HTMLDivElement>(null)
  const alive = useRef(true)
  const firstLayout = useRef(true)
  const keepScroll = useRef<{ height: number; top: number } | null>(null)
  const lastRead = useRef(0)
  const reading = useRef(false)
  const typingSent = useRef(0)
  const typingTimer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const inputId = useId()
  const name = conversation?.other_username || 'Friend'

  function stopTyping() {
    if (typingTimer.current) clearTimeout(typingTimer.current)
    if (typingSent.current) wsClient.send('typing:stop', { conversationId: Number(id) })
    typingSent.current = 0
  }
  useEffect(() => {
    alive.current = true
    let expiry: ReturnType<typeof setTimeout> | undefined
    const start = wsClient.on('typing:start', (payload) => {
      const event = payload as { conversationId?: unknown; userId?: unknown } | undefined
      if (event?.conversationId !== Number(id) || event.userId === me) return
      setTyping(true); if (expiry) clearTimeout(expiry)
      expiry = setTimeout(() => setTyping(false), 4000)
    })
    const stop = wsClient.on('typing:stop', (payload) => {
      if ((payload as { conversationId?: unknown } | undefined)?.conversationId === Number(id)) setTyping(false)
    })
    return () => {
      alive.current = false; start(); stop(); if (expiry) clearTimeout(expiry)
      if (typingTimer.current) clearTimeout(typingTimer.current)
      if (typingSent.current) wsClient.send('typing:stop', { conversationId: Number(id) })
    }
  }, [id, me])

  useLayoutEffect(() => {
    const node = log.current
    if (!node) return
    if (keepScroll.current) {
      node.scrollTop = keepScroll.current.top + node.scrollHeight - keepScroll.current.height
      keepScroll.current = null
    } else if (atBottom || firstLayout.current) node.scrollTop = node.scrollHeight
    if (history.loaded) firstLayout.current = false
  }, [history.messages, history.loaded, atBottom])

  const latestId = history.messages.reduce((max, message) => Math.max(max, message.id), 0)
  useEffect(() => {
    if (!history.loaded || loading || error || !foreground || !atBottom || reading.current || latestId <= lastRead.current) return
    const state = useChatStore.getState()
    if (!state.open || state.conversationId !== id || document.hidden) return
    reading.current = true
    let successful = false
    void api.post(`/conversations/${id}/read`)
      .then(() => {
        if (!alive.current || useAuthStore.getState().user?.id !== me) return
        successful = true
        lastRead.current = latestId
        useChatStore.getState().markRead(id, latestId)
        refreshChatInbox()
      })
      .catch(() => { if (alive.current) setActionError('Could not update read status. Use Retry to try again.') })
      .finally(() => { reading.current = false; if (alive.current && successful) setReadRetry((value) => value + 1) })
  }, [id, me, latestId, history.loaded, loading, error, foreground, atBottom, readRetry])

  async function send(event: FormEvent) {
    event.preventDefault()
    if (!draft.trim() || sending || blocked || loading) return
    const viewer = useAuthStore.getState().user?.id
    setSending(true); setActionError(''); stopTyping()
    try {
      const message = await api.post<ChatMessage>(`/conversations/${id}/messages`, { body: draft.trim() })
      if (viewer !== useAuthStore.getState().user?.id) return
      useChatStore.getState().appendMessages(id, [message])
      refreshChatInbox()
      if (alive.current) { setDraft(''); setAtBottom(true) }
    } catch (caught) {
      if (!alive.current) return
      setActionError(caught instanceof Error ? caught.message : 'Could not send message.')
      if (caught instanceof ApiError && caught.status === 403) setBlocked(true)
    } finally { if (alive.current) setSending(false) }
  }

  async function older() {
    if (olderBusy || !log.current) return
    keepScroll.current = { height: log.current.scrollHeight, top: log.current.scrollTop }
    setOlderBusy(true); setActionError('')
    try { await loadOlder() }
    catch (caught) {
      keepScroll.current = null
      if (alive.current) setActionError(caught instanceof Error ? caught.message : 'Could not load older messages.')
    } finally { if (alive.current) setOlderBusy(false) }
  }

  function changeDraft(value: string) {
    setDraft(value)
    if (!value.trim()) { stopTyping(); return }
    if (Date.now() - typingSent.current > 1500) {
      if (wsClient.send('typing:start', { conversationId: Number(id) })) typingSent.current = Date.now()
    }
    if (typingTimer.current) clearTimeout(typingTimer.current)
    typingTimer.current = setTimeout(stopTyping, 1800)
  }

  return <div className="flex min-h-0 flex-1 flex-col">
    <div className="flex items-center gap-3 border-b border-line px-5 py-3">
      <Avatar name={name} status={online ? 'online' : 'offline'} size="sm" />
      <div><h2 className="font-semibold">{name}</h2><p className="text-xs text-ink-muted">{online ? 'Online' : 'Offline'}</p></div>
    </div>
    {(error || actionError) && <div className="space-y-2 border-b border-line p-3">
      <p role="alert" className="text-sm">{error || actionError}</p>
      <Button size="sm" variant="secondary" onClick={() => { setActionError(''); setReadRetry((value) => value + 1); retry() }}>Retry</Button>
    </div>}
    <div ref={log} role="log" aria-label={`Messages with ${name}`} aria-live="polite" tabIndex={0}
      onScroll={(event) => {
        const node = event.currentTarget
        setAtBottom(node.scrollHeight - node.clientHeight - node.scrollTop < 24)
      }} className="min-h-0 flex-1 space-y-3 overflow-y-auto overscroll-contain p-5">
      {history.hasOlder && <Button size="sm" variant="secondary" disabled={olderBusy} onClick={() => void older()}>
        {olderBusy ? 'Loading…' : 'Load older messages'}
      </Button>}
      {loading && !history.loaded && <p role="status" className="text-sm text-ink-muted">Loading messages…</p>}
      {history.messages.map((message) => <div key={message.id} className={`flex ${message.sender_id === me ? 'justify-end' : 'justify-start'}`}>
        <p className={`max-w-[85%] whitespace-pre-wrap break-words rounded-lg px-4 py-2 text-sm ${message.sender_id === me ? 'bg-brand text-white' : 'bg-surface-muted text-ink'}`}>
          <span className="sr-only">{message.sender_id === me ? 'You' : name}: </span>{message.body}
        </p>
      </div>)}
      {history.loaded && !history.messages.length && <p className="text-sm text-ink-muted">No messages yet.</p>}
    </div>
    {!atBottom && <button type="button" className="border-t border-line px-4 py-2 text-sm font-medium text-brand"
      onClick={() => { setAtBottom(true); if (log.current) log.current.scrollTop = log.current.scrollHeight }}>Jump to latest messages</button>}
    {typing && <p className="px-5 py-1 text-xs text-ink-muted">{name} is typing…</p>}
    <form onSubmit={(event) => void send(event)} className="flex gap-3 border-t border-line bg-surface p-4">
      <label htmlFor={inputId} className="sr-only">Message</label>
      <input id={inputId} maxLength={2000} value={draft} disabled={sending || blocked || !history.loaded}
        onChange={(event) => changeDraft(event.target.value)} placeholder={`Message ${name}…`}
        className="min-w-0 flex-1 rounded-md border border-line bg-transparent px-3 py-2 text-sm" />
      <Button type="submit" disabled={sending || blocked || loading || !history.loaded || !draft.trim()}>Send</Button>
    </form>
  </div>
}
