import { create } from 'zustand'

type ChatState = {
  open: boolean
  conversationId: string | null
  showInbox: () => void
  showConversation: (id: number | string) => void
  close: () => void
}
export const useChatStore = create<ChatState>()((set) => ({
  open: false,
  conversationId: null,
  showInbox: () => set({ open: true, conversationId: null }),
  showConversation: (id) => set({ open: true, conversationId: String(id) }),
  close: () => set({ open: false, conversationId: null }),
}))

// Read state changes immediately refresh the header; the REST API stays authoritative.
export function refreshChatInbox() {
  window.dispatchEvent(new Event('chat-inbox-changed'))
}
