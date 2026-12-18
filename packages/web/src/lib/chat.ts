import { useRef, useState } from 'react'
import { api } from '@/lib/api'
import { useAuthStore } from '@/stores/auth'
import { useChatStore } from '@/stores/chat'

export type Conversation = {
  id: number
  other_user_id: number
  other_username: string
  unread_count: number
}

export function useStartChat() {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const pending = useRef(false)
  async function start(userId: number) {
    if (pending.current) return
    const viewer = useAuthStore.getState().user?.id
    pending.current = true; setBusy(true); setError('')
    try {
      const conversation = await api.post<Conversation>('/conversations', { user_id: userId })
      if (viewer === useAuthStore.getState().user?.id) {
        if (viewer) useChatStore.getState().claimViewer(viewer)
        useChatStore.getState().upsertConversation(conversation)
        useChatStore.getState().showConversation(conversation.id)
      }
    } catch (e) {
      if (viewer === useAuthStore.getState().user?.id) setError(e instanceof Error ? e.message : 'Could not open chat.')
    } finally { pending.current = false; setBusy(false) }
  }
  return { start, busy, error }
}
