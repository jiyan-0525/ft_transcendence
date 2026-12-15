import { useEffect } from 'react'
import { api } from '@/lib/api'
import { useMocks } from '@/lib/auth'
import { messageFrame } from '@/lib/chatMessages'
import type { Conversation } from '@/lib/chat'
import { wsClient } from '@/lib/ws'
import { useAuthStore } from '@/stores/auth'
import { useChatStore } from '@/stores/chat'

export function useChatInbox(onError: (message: string) => void) {
  const me = useAuthStore((state) => state.user?.id)
  useEffect(() => {
    if (!me || useMocks) return
    let active = true
    let pending = false
    let queued = false
    let version = 0
    const controller = new AbortController()
    async function load() {
      if (!active || document.hidden) return
      if (pending) { queued = true; return }
      pending = true
      const current = version
      try {
        const rows = await api.get<Conversation[]>('/conversations', { signal: controller.signal })
        if (active && current === version && useChatStore.getState().viewerId === me) { useChatStore.getState().setConversations(rows); onError('') }
        else queued = true
      } catch { if (active) onError('Could not update conversations.') }
      finally {
        pending = false
        if (active && queued) { queued = false; void load() }
      }
    }
    const refresh = () => { version += 1; void load() }
    const offs = [
      wsClient.on('chat:message', (payload) => {
        const frame = messageFrame(payload)
        if (!frame || !active || useChatStore.getState().viewerId !== me || useAuthStore.getState().user?.id !== me) return
        useChatStore.getState().receiveMessage(frame.conversationId, frame.message, me)
        refresh()
      }),
      wsClient.on('open', () => { useChatStore.setState({ connected: true, onlineIds: [] }); refresh() }),
      wsClient.on('close', () => { useChatStore.setState({ connected: false, onlineIds: [] }) }),
      wsClient.on('ws:ready', () => { useChatStore.setState({ connected: true, onlineIds: [] }); refresh() }),
      wsClient.on('presence:update', (payload) => {
        if (!payload || typeof payload !== 'object') return
        const { userId, online } = payload as { userId?: unknown; online?: unknown }
        if (!Number.isInteger(userId) || typeof online !== 'boolean') return
        useChatStore.setState((state) => ({ onlineIds: online
          ? [...new Set([...state.onlineIds, Number(userId)])] : state.onlineIds.filter((id) => id !== userId) }))
      }),
    ]
    useChatStore.setState({ connected: Boolean(wsClient.connected) })
    void load()
    const timer = window.setInterval(refresh, 10000)
    window.addEventListener('focus', refresh)
    document.addEventListener('visibilitychange', refresh)
    window.addEventListener('chat-inbox-changed', refresh)
    window.addEventListener('chat-opened', refresh)
    return () => {
      active = false; controller.abort(); window.clearInterval(timer); offs.forEach((off) => off())
      window.removeEventListener('focus', refresh)
      document.removeEventListener('visibilitychange', refresh)
      window.removeEventListener('chat-inbox-changed', refresh)
      window.removeEventListener('chat-opened', refresh)
    }
  }, [me, onError])
}
