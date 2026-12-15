import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '@/lib/api'
import { wsClient } from '@/lib/ws'

export const NOTIFICATIONS_READ = 'notifications-read'

/** Count stays live while the dropdown is closed; keyed by the signed-in user. */
export function useUnreadNotifications() {
  const [count, setCount] = useState(0)
  const [error, setError] = useState('')
  const generation = useRef(0)
  const updateCount = useCallback((value: number) => {
    generation.current += 1
    setCount(value)
    setError('')
  }, [])

  useEffect(() => {
    let active = true
    const controller = new AbortController()
    async function refresh() {
      if (document.hidden) return
      const request = ++generation.current
      try {
        const result = await api.get<{ unread_count: number }>('/notifications/unread-count', { signal: controller.signal })
        if (active && request === generation.current) { setCount(result.unread_count); setError('') }
      } catch {
        if (active && request === generation.current) setError('Could not update unread notifications.')
      }
    }
    const update = () => { void refresh() }
    const onRead = (event: Event) => {
      const value = (event as CustomEvent<{ unreadCount: number }>).detail?.unreadCount
      if (typeof value === 'number') updateCount(value)
      update()
    }
    update()
    const timer = window.setInterval(update, 30000)
    const offNotification = wsClient.on('notification:new', update)
    const offOpen = wsClient.on('open', update)
    window.addEventListener('focus', update)
    document.addEventListener('visibilitychange', update)
    window.addEventListener(NOTIFICATIONS_READ, onRead)
    return () => {
      active = false; controller.abort(); window.clearInterval(timer)
      offNotification(); offOpen()
      window.removeEventListener('focus', update)
      document.removeEventListener('visibilitychange', update)
      window.removeEventListener(NOTIFICATIONS_READ, onRead)
    }
  }, [updateCount])
  return { count, error, updateCount }
}
