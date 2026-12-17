import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '@/lib/api'
import { compareMessages, messageFrame, syncMessages, type ChatMessage } from '@/lib/chatMessages'
import { wsClient } from '@/lib/ws'
import { EMPTY_HISTORY, useChatStore } from '@/stores/chat'

export function useChatHistory(id: string) {
  const history = useChatStore((state) => state.histories[id]) ?? EMPTY_HISTORY
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [foreground, setForeground] = useState(!document.hidden)
  const [retry, setRetry] = useState(0)
  const lifecycle = useRef(0)
  useEffect(() => {
    lifecycle.current += 1
    const viewer = useChatStore.getState().viewerId
    let active = true
    let pending = false
    let queued = false
    const controller = new AbortController()
    async function sync() {
      if (!active || document.hidden) return
      if (pending) { queued = true; return }
      pending = true; setLoading(true)
      try {
        const cache = useChatStore.getState().histories[id] ?? EMPTY_HISTORY
        const result = await syncMessages(id, cache.through, controller.signal, cache.supportsAfter)
        if (!active || useChatStore.getState().viewerId !== viewer) return
        useChatStore.getState().appendMessages(id, result.messages, {
          loaded: true, through: result.through, supportsAfter: result.supportsAfter,
          ...(result.hasOlder === undefined ? {} : { hasOlder: result.hasOlder }),
        })
        setError('')
      } catch (caught) { if (active) setError(caught instanceof Error ? caught.message : 'Could not load messages.') }
      finally {
        pending = false
        if (active && queued) { queued = false; void sync() }
        else if (active) setLoading(false)
      }
    }
    const update = () => { setForeground(!document.hidden); void sync() }
    const offs = [
      wsClient.on('open', update),
      wsClient.on('chat:message', (payload) => { if (messageFrame(payload)?.conversationId === id) update() }),
    ]
    update()
    const timer = window.setInterval(update, 10000)
    window.addEventListener('focus', update)
    document.addEventListener('visibilitychange', update)
    return () => {
      lifecycle.current += 1
      active = false; controller.abort(); window.clearInterval(timer); offs.forEach((off) => off())
      window.removeEventListener('focus', update)
      document.removeEventListener('visibilitychange', update)
    }
  }, [id, retry])

  const loadOlder = useCallback(async () => {
    const cache = useChatStore.getState().histories[id]
    if (!cache?.messages.length) return
    const oldest = [...cache.messages].sort(compareMessages)[0]!
    const epoch = lifecycle.current
    const viewer = useChatStore.getState().viewerId
    const rows = await api.get<ChatMessage[]>(`/conversations/${id}/messages?before=${oldest.id}`)
    if (epoch === lifecycle.current && viewer === useChatStore.getState().viewerId) useChatStore.getState().appendMessages(id, rows, { hasOlder: rows.length === 50 })
  }, [id])
  return { history, loading, error, foreground, loadOlder, retry: () => setRetry((value) => value + 1) }
}
