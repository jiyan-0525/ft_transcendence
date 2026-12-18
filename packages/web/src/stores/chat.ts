import { create } from 'zustand'
import type { Conversation } from '@/lib/chat'
import { mergeMessages, type ChatMessage } from '@/lib/chatMessages'

export type ChatHistory = {
  messages: ChatMessage[]
  through: ChatMessage | null
  loaded: boolean
  hasOlder: boolean
  supportsAfter: boolean
}
export const EMPTY_HISTORY: ChatHistory = { messages: [], through: null, loaded: false, hasOlder: false, supportsAfter: true }

type ChatState = {
  viewerId: number | null
  open: boolean
  conversationId: string | null
  tabs: string[]
  conversations: Conversation[]
  histories: Record<string, ChatHistory>
  onlineIds: number[]
  connected: boolean
  showInbox: () => void
  showConversation: (id: number | string) => void
  close: () => void
  closeTab: (id: string) => void
  reset: () => void
  claimViewer: (id: number) => void
  setConversations: (rows: Conversation[]) => void
  upsertConversation: (row: Conversation) => void
  appendMessages: (id: string, messages: ChatMessage[], meta?: Partial<Omit<ChatHistory, 'messages'>>) => void
  receiveMessage: (id: string, message: ChatMessage, me: number) => void
  markRead: (id: string, through: number) => void
}
const empty = () => ({ viewerId: null, open: false, conversationId: null, tabs: [], conversations: [], histories: {}, onlineIds: [], connected: false })
export const useChatStore = create<ChatState>()((set) => ({
  ...empty(),
  showInbox: () => set({ open: true, conversationId: null }),
  showConversation: (id) => {
    const value = Number(id)
    if (!Number.isInteger(value) || value < 1 || value > 2147483647) return
    set((state) => ({ open: true, conversationId: String(value),
      tabs: state.tabs.includes(String(value)) ? state.tabs : [...state.tabs, String(value)] }))
  },
  close: () => set({ open: false, conversationId: null }),
  closeTab: (id) => set((state) => {
    const index = state.tabs.indexOf(id)
    const tabs = state.tabs.filter((tab) => tab !== id)
    const histories = { ...state.histories }
    delete histories[id]
    return { tabs, histories,
      conversationId: state.conversationId === id ? tabs[Math.max(0, index - 1)] ?? null : state.conversationId }
  }),
  reset: () => set(empty()),
  claimViewer: (id) => set((state) => state.viewerId === id ? {} : { ...empty(), viewerId: id }),
  setConversations: (rows) => set({ conversations: rows }),
  upsertConversation: (row) => set((state) => ({ conversations: [row, ...state.conversations.filter((item) => item.id !== row.id)] })),
  appendMessages: (id, messages, meta = {}) => set((state) => {
    const previous = state.histories[id] ?? EMPTY_HISTORY
    return { histories: { ...state.histories, [id]: { ...previous, ...meta, messages: mergeMessages(previous.messages, messages) } } }
  }),
  receiveMessage: (id, message, me) => set((state) => {
    const previous = state.histories[id] ?? EMPTY_HISTORY
    const duplicate = previous.messages.some((item) => item.id === message.id)
    const messages = mergeMessages(previous.messages, [message])
    return {
      histories: { ...state.histories, [id]: { ...previous,
        messages: !previous.loaded && !state.tabs.includes(id) ? messages.slice(-50) : messages } },
      conversations: duplicate || message.sender_id === me ? state.conversations : state.conversations.map((item) =>
        String(item.id) === id ? { ...item, unread_count: item.unread_count + 1 } : item),
    }
  }),
  markRead: (id, through) => set((state) => {
    if (state.histories[id]?.messages.some((message) => message.id > through)) return {}
    return { conversations: state.conversations.map((item) => String(item.id) === id ? { ...item, unread_count: 0 } : item) }
  }),
}))

// Read state changes immediately refresh the header; the REST API stays authoritative.
export function refreshChatInbox() {
  window.dispatchEvent(new Event('chat-inbox-changed'))
}
