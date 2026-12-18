import { afterEach, expect, it } from 'vitest'
import { useChatStore } from './chat'
import type { ChatMessage } from '@/lib/chatMessages'
const row: ChatMessage = { id: 2, conversation_id: 7, sender_id: 2, body: 'Private', created_at: '2026-12-15T12:00:00Z' }
afterEach(() => useChatStore.getState().reset())
it('does not advance the REST checkpoint from socket messages and preserves unread arriving during acknowledgement', () => {
  const store = useChatStore.getState(); store.claimViewer(1)
  store.setConversations([{ id: 7, other_user_id: 2, other_username: 'Bob', unread_count: 1 }])
  store.appendMessages('7', [{ ...row, id: 1 }], { through: { ...row, id: 1 }, loaded: true })
  store.receiveMessage('7', row, 1); store.receiveMessage('7', row, 1)
  expect(useChatStore.getState().histories['7']?.through?.id).toBe(1)
  expect(useChatStore.getState().conversations[0]?.unread_count).toBe(2)
  store.markRead('7', 1); expect(useChatStore.getState().conversations[0]?.unread_count).toBe(2)
  store.markRead('7', 2); expect(useChatStore.getState().conversations[0]?.unread_count).toBe(0)
})
it('clears private caches when the viewer changes and closes tabs without duplicates', () => {
  const store = useChatStore.getState(); store.claimViewer(1); store.showConversation(7); store.showConversation('7')
  store.appendMessages('7', [row]); store.showConversation(8)
  expect(useChatStore.getState().tabs).toEqual(['7', '8'])
  store.closeTab('8'); expect(useChatStore.getState().conversationId).toBe('7')
  store.claimViewer(2)
  expect(useChatStore.getState()).toMatchObject({ viewerId: 2, histories: {}, conversations: [], tabs: [], open: false })
})
