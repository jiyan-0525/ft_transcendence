import { useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent } from 'react'
import { createPortal } from 'react-dom'
import { useChatStore } from '@/stores/chat'
import { useAuthStore } from '@/stores/auth'
import { Avatar } from '@/components/ui'
import UnreadBadge from '@/components/notifications/UnreadBadge'
import ChatThread from './ChatThread'
import { useChatInbox } from './useChatInbox'

function Count({ count }: { count: number }) {
  return count > 0 ? <span aria-hidden="true" className="ml-2 inline-flex h-5 min-w-5 items-center justify-center rounded-full bg-danger px-1 text-[11px] font-bold text-white">{count > 99 ? '99+' : count}</span> : null
}

/** One header icon, one right-side drawer, one active conversation body. */
export default function ChatMenu() {
  const viewer = useAuthStore((state) => state.user?.id)
  const owner = useChatStore((state) => state.viewerId)
  const storedOpen = useChatStore((state) => state.open)
  const open = storedOpen && Boolean(viewer) && owner === viewer
  const active = useChatStore((state) => state.conversationId)
  const tabs = useChatStore((state) => state.tabs)
  const conversations = useChatStore((state) => state.conversations)
  const onlineIds = useChatStore((state) => state.onlineIds)
  const connected = useChatStore((state) => state.connected)
  const [error, setError] = useState('')
  const trigger = useRef<HTMLButtonElement>(null)
  const panel = useRef<HTMLElement>(null)
  const unread = owner === viewer ? conversations.reduce((sum, conversation) => sum + conversation.unread_count, 0) : 0
  useChatInbox(setError)

  useLayoutEffect(() => { if (viewer) useChatStore.getState().claimViewer(viewer) }, [viewer])
  useEffect(() => () => { if (useChatStore.getState().viewerId === viewer) useChatStore.getState().reset() }, [viewer])
  useEffect(() => {
    if (!open) return
    window.dispatchEvent(new Event('chat-opened'))
    const returnFocus = trigger.current
    const previousOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    panel.current?.focus()
    function key(event: globalThis.KeyboardEvent) {
      if (event.key === 'Escape') { event.preventDefault(); useChatStore.getState().close(); return }
      if (event.key !== 'Tab') return
      const nodes = [...(panel.current?.querySelectorAll<HTMLElement>('button:not([disabled]), a[href], input:not([disabled]), [tabindex="0"]') ?? [])]
        .filter((node) => node.tabIndex >= 0)
      const first = nodes[0], last = nodes.at(-1)
      if (!first || !last) { event.preventDefault(); panel.current?.focus(); return }
      if (event.shiftKey && (document.activeElement === first || document.activeElement === panel.current)) {
        event.preventDefault(); last.focus()
      } else if (!event.shiftKey && (document.activeElement === last || document.activeElement === panel.current)) {
        event.preventDefault(); first.focus()
      }
    }
    document.addEventListener('keydown', key)
    return () => {
      document.body.style.overflow = previousOverflow
      document.removeEventListener('keydown', key)
      returnFocus?.focus()
    }
  }, [open])

  function moveTab(event: KeyboardEvent<HTMLButtonElement>) {
    const nodes = [...(event.currentTarget.closest('[role="tablist"]')?.querySelectorAll<HTMLButtonElement>('[role="tab"]') ?? [])]
    const index = nodes.indexOf(event.currentTarget)
    let target: HTMLButtonElement | undefined
    if (event.key === 'ArrowRight') target = nodes[(index + 1) % nodes.length]
    if (event.key === 'ArrowLeft') target = nodes[(index - 1 + nodes.length) % nodes.length]
    if (event.key === 'Home') target = nodes[0]
    if (event.key === 'End') target = nodes.at(-1)
    if (target) { event.preventDefault(); target.click(); target.focus() }
  }

  return <>
    <button ref={trigger} type="button" aria-label={unread ? `Messages, ${unread} unread` : 'Messages'}
      aria-expanded={open} aria-haspopup="dialog" aria-controls="chat-drawer"
      onClick={() => open ? useChatStore.getState().close() : useChatStore.getState().showInbox()}
      className="relative grid h-11 w-11 place-items-center rounded-full text-ink-muted hover:bg-surface-muted">
      <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" className="h-6 w-6">
        <path d="M21 11.5a8.4 8.4 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.4 8.4 0 0 1-3.8-.9L3 21l1.9-5.7a8.4 8.4 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.4 8.4 0 0 1 3.8-.9h.5a8.5 8.5 0 0 1 8 8v.5Z" />
      </svg>
      <UnreadBadge count={unread} testId="chat-unread-dot" />
    </button>
    {open && createPortal(<div className="fixed inset-0 z-[60]">
      <div aria-hidden="true" className="absolute inset-0 bg-black/25" onMouseDown={() => useChatStore.getState().close()} />
      <section ref={panel} id="chat-drawer" role="dialog" aria-modal="true" aria-label="Messages" tabIndex={-1}
        className="absolute inset-y-0 right-0 flex w-full max-w-[42rem] flex-col border-l border-line bg-surface shadow-xl motion-safe:animate-[chat-drawer-in_180ms_ease-out]">
        <div className="flex items-center justify-between border-b border-line px-5 py-4">
          <div><h1 className="text-xl font-bold">Messages</h1><p className="text-xs text-ink-muted">{connected ? 'Connected' : 'Reconnecting…'}</p></div>
          <button type="button" aria-label="Close messages" onClick={() => useChatStore.getState().close()}
            className="rounded px-3 py-2 text-sm text-ink-muted hover:bg-surface-muted">Close</button>
        </div>
        <div role="tablist" aria-label="Open conversations" className="flex shrink-0 gap-1 overflow-x-auto border-b border-line px-3 py-2">
          <button role="tab" type="button" id="chat-tab-inbox" aria-selected={active === null} aria-controls="chat-inbox"
            tabIndex={active === null ? 0 : -1} onKeyDown={moveTab} onClick={() => useChatStore.getState().showInbox()}
            className={`shrink-0 rounded px-3 py-2 text-sm ${active === null ? 'bg-brand text-white' : 'hover:bg-surface-muted'}`}>
            Conversations<Count count={unread} />
          </button>
          {tabs.map((id) => {
            const row = conversations.find((item) => String(item.id) === id)
            const name = row?.other_username || 'Conversation'
            return <div key={id} className={`flex shrink-0 items-center rounded ${active === id ? 'bg-brand text-white' : 'hover:bg-surface-muted'}`}>
              <button type="button" role="tab" id={`chat-tab-${id}`} aria-selected={active === id} aria-controls={`chat-panel-${id}`}
                aria-label={row?.unread_count ? `${name}, ${row.unread_count} unread` : name}
                tabIndex={active === id ? 0 : -1} onKeyDown={moveTab} onClick={() => useChatStore.getState().showConversation(id)}
                className="flex items-center px-3 py-2 text-sm">{name}<Count count={row?.unread_count ?? 0} /></button>
              <button type="button" aria-label={`Close conversation with ${name}`} onClick={() => useChatStore.getState().closeTab(id)}
                className="mr-1 rounded px-2 py-1 text-sm hover:bg-black/10">×</button>
            </div>
          })}
        </div>
        {error && <p role="alert" className="border-b border-line p-3 text-sm">{error}</p>}
        {active === null ? <div id="chat-inbox" role="tabpanel" aria-labelledby="chat-tab-inbox" className="min-h-0 flex-1 overflow-y-auto p-4">
          {!conversations.length && <p className="p-3 text-sm text-ink-muted">No conversations yet. Start a chat from Friends or a friend’s profile.</p>}
          {conversations.map((row) => <button key={row.id} type="button"
            aria-label={row.unread_count ? `${row.other_username}, ${row.unread_count} unread` : row.other_username}
            onClick={() => useChatStore.getState().showConversation(row.id)}
            className="flex w-full items-center gap-3 rounded-lg p-3 text-left hover:bg-surface-muted">
            <Avatar name={row.other_username} status={onlineIds.includes(row.other_user_id) ? 'online' : 'offline'} size="sm" />
            <span className="min-w-0 flex-1 truncate font-medium">{row.other_username}</span><Count count={row.unread_count} />
          </button>)}
        </div> : <div id={`chat-panel-${active}`} role="tabpanel" aria-labelledby={`chat-tab-${active}`} className="flex min-h-0 flex-1 flex-col">
          <ChatThread key={active} id={active} />
        </div>}
      </section>
    </div>, document.body)}
  </>
}
