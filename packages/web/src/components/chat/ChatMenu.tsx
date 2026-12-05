import { useEffect, useRef, useState } from 'react'
import { api } from '@/lib/api'
import { useMocks } from '@/lib/auth'
import { wsClient } from '@/lib/ws'
import type { Conversation } from '@/lib/chat'
import { useChatStore } from '@/stores/chat'
import { MessageView } from '@/pages/MessagesPage'

/** Mounted only for the current authenticated user, keyed by their numeric ID. */
export default function ChatMenu() {
  const open = useChatStore((s) => s.open)
  const conversationId = useChatStore((s) => s.conversationId)
  const [unread, setUnread] = useState(0)
  const [error, setError] = useState('')
  const [refresh, setRefresh] = useState(0)
  const root = useRef<HTMLDivElement>(null)
  const trigger = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    if (useMocks) return
    let active = true
    let pending = false
    let queued = false
    const controller = new AbortController()
    async function load() {
      if (document.hidden || !active) return
      if (pending) { queued = true; return }
      pending = true
      try {
        const rows = await api.get<Conversation[]>('/conversations', { signal: controller.signal })
        if (active) { setUnread(rows.reduce((sum, c) => sum + c.unread_count, 0)); setError('') }
      } catch {
        if (active) setError('Could not update unread messages.')
      } finally {
        pending = false
        if (queued && active) { queued = false; void load() }
      }
    }
    const update = () => { void load() }
    update()
    const timer = window.setInterval(update, 5000)
    window.addEventListener('focus', update)
    document.addEventListener('visibilitychange', update)
    window.addEventListener('chat-inbox-changed', update)
    // Reconnect recovers state from REST. Jinks' domain event contract remains separate.
    const off = wsClient.on('open', update)
    return () => {
      active = false; controller.abort(); window.clearInterval(timer); off()
      window.removeEventListener('focus', update)
      document.removeEventListener('visibilitychange', update)
      window.removeEventListener('chat-inbox-changed', update)
    }
  }, [refresh])

  useEffect(() => () => useChatStore.getState().close(), [])
  useEffect(() => {
    if (!open) return
    function close() { useChatStore.getState().close(); trigger.current?.focus() }
    function key(e: KeyboardEvent) { if (e.key === 'Escape') close() }
    function outside(e: PointerEvent) { if (!root.current?.contains(e.target as Node)) useChatStore.getState().close() }
    document.addEventListener('keydown', key)
    document.addEventListener('pointerdown', outside)
    // Focus the newly opened panel; Escape returns to the icon.
    root.current?.querySelector<HTMLElement>('[role="dialog"]')?.focus()
    return () => { document.removeEventListener('keydown', key); document.removeEventListener('pointerdown', outside) }
  }, [open])

  return <div ref={root} className="relative">
    <button ref={trigger} type="button" aria-label={unread ? `Messages, ${unread} unread` : 'Messages'}
      aria-expanded={open} aria-controls="chat-panel" aria-haspopup="dialog"
      onClick={() => open ? useChatStore.getState().close() : useChatStore.getState().showInbox()}
      className="relative grid h-11 w-11 place-items-center rounded-full text-ink-muted hover:bg-surface-muted">
      <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" className="h-6 w-6">
        <path d="M21 11.5a8.4 8.4 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.4 8.4 0 0 1-3.8-.9L3 21l1.9-5.7a8.4 8.4 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.4 8.4 0 0 1 3.8-.9h.5a8.5 8.5 0 0 1 8 8v.5Z" />
      </svg>
      {unread > 0 && <span data-testid="chat-unread-dot" aria-hidden="true" className="absolute right-1 top-1 h-2.5 w-2.5 rounded-full bg-danger ring-2 ring-surface" />}
      {error && <span className="sr-only">Unread count unavailable</span>}
    </button>
    {open && <section id="chat-panel" role="dialog" aria-label="Messages" tabIndex={-1}
      className="fixed inset-x-3 top-20 z-50 max-h-[75vh] overflow-y-auto rounded-lg border border-line bg-surface p-3 shadow-soft sm:absolute sm:left-auto sm:right-0 sm:top-12 sm:w-[26rem]">
      <div className="mb-2 flex items-center justify-between gap-3">
        <button type="button" onClick={() => useChatStore.getState().showInbox()} className="font-semibold hover:underline">Inbox</button>
        <button type="button" aria-label="Close messages" onClick={() => { useChatStore.getState().close(); trigger.current?.focus() }}>Close</button>
      </div>
      {error && <p role="alert" className="mb-2 text-sm">{error} <button type="button" onClick={() => setRefresh((n) => n + 1)}>Retry</button></p>}
      <MessageView key={conversationId ?? 'inbox'} conversationId={conversationId ?? undefined}
        onSelect={(id) => useChatStore.getState().showConversation(id)} />
    </section>}
  </div>
}
