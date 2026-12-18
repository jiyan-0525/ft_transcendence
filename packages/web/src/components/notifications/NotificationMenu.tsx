import { useEffect, useRef, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import NotificationInbox from './NotificationInbox'
import UnreadBadge from './UnreadBadge'
import { useUnreadNotifications } from './useUnreadNotifications'
import { useChatStore } from '@/stores/chat'

export default function NotificationMenu() {
  const [open, setOpen] = useState(false)
  const { count, error, updateCount } = useUnreadNotifications()
  const root = useRef<HTMLDivElement>(null)
  const trigger = useRef<HTMLButtonElement>(null)
  const location = useLocation()
  const chatOpen = useChatStore((state) => state.open)
  useEffect(() => { if (chatOpen) setOpen(false) }, [chatOpen])

  useEffect(() => { setOpen(false) }, [location.pathname])
  useEffect(() => {
    if (!open) return
    root.current?.querySelector<HTMLElement>('[role="dialog"]')?.focus()
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') { setOpen(false); trigger.current?.focus() }
    }
    const outside = (event: PointerEvent) => {
      if (!root.current?.contains(event.target as Node)) setOpen(false)
    }
    document.addEventListener('keydown', onKey)
    document.addEventListener('pointerdown', outside)
    return () => { document.removeEventListener('keydown', onKey); document.removeEventListener('pointerdown', outside) }
  }, [open])

  return <div ref={root} className="relative">
    <button ref={trigger} type="button" aria-label={count ? `Notifications, ${count} unread` : 'Notifications'}
      aria-expanded={open} aria-haspopup="dialog" aria-controls="notification-panel"
      onClick={() => setOpen((value) => !value)}
      className="relative grid h-11 w-11 place-items-center rounded-full text-ink-muted hover:bg-surface-muted">
      <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" className="h-6 w-6">
        <path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
      <UnreadBadge count={count} testId="notification-unread-badge" />
      {error && <span className="sr-only">Unread count unavailable</span>}
    </button>
    {open && <section id="notification-panel" role="dialog" aria-label="Notifications" tabIndex={-1}
      className="fixed inset-x-3 top-20 z-50 overflow-hidden rounded-lg border border-line bg-surface shadow-soft sm:absolute sm:left-auto sm:right-0 sm:top-12 sm:w-[25rem]">
      <div className="flex items-center justify-between border-b border-line px-4 py-3">
        <h2 className="font-semibold">Notifications</h2>
        <button type="button" aria-label="Close notifications" onClick={() => { setOpen(false); trigger.current?.focus() }}
          className="rounded px-2 py-1 text-ink-muted hover:bg-surface-muted">Close</button>
      </div>
      <NotificationInbox compact onUnreadCountChange={updateCount} onNavigate={() => setOpen(false)} />
      <Link to="/notifications" onClick={() => setOpen(false)} className="block border-t border-line p-3 text-center text-sm font-medium text-brand hover:underline">See all notifications</Link>
    </section>}
  </div>
}
