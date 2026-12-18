import { api, ApiError } from '@/lib/api'

export type ChatMessage = {
  id: number
  conversation_id: number
  sender_id: number
  body: string
  created_at: string
}

export function compareMessages(a: ChatMessage, b: ChatMessage) {
  return (Date.parse(a.created_at) || 0) - (Date.parse(b.created_at) || 0) || a.id - b.id
}

export function mergeMessages(current: ChatMessage[], incoming: ChatMessage[]): ChatMessage[] {
  const rows = new Map(current.map((message) => [message.id, message]))
  incoming.forEach((message) => rows.set(message.id, message))
  return [...rows.values()].sort(compareMessages)
}

export function messageFrame(value: unknown): { conversationId: string; message: ChatMessage } | null {
  if (!value || typeof value !== 'object') return null
  const frame = value as { conversationId?: unknown; message?: Partial<ChatMessage> }
  const message = frame.message
  if (!Number.isInteger(frame.conversationId) || Number(frame.conversationId) < 1 || !message
    || message.conversation_id !== frame.conversationId || !Number.isInteger(message.id) || Number(message.id) < 1
    || !Number.isInteger(message.sender_id) || typeof message.body !== 'string' || typeof message.created_at !== 'string') return null
  return { conversationId: String(frame.conversationId), message: message as ChatMessage }
}

type SyncResult = { messages: ChatMessage[]; through: ChatMessage | null; hasOlder?: boolean; supportsAfter: boolean }

/** Recover every missed page, including servers where PR #46 is not merged yet. */
export async function syncMessages(
  id: string, anchor: ChatMessage | null, signal: AbortSignal, supportsAfter: boolean,
): Promise<SyncResult> {
  const path = `/conversations/${id}/messages`
  const get = async (suffix = '') => {
    signal.throwIfAborted()
    const result = await api.get<ChatMessage[]>(path + suffix, { signal })
    signal.throwIfAborted()
    return result
  }
  if (!anchor) {
    const rows = await get()
    const ordered = mergeMessages([], rows)
    return { messages: ordered, through: ordered.at(-1) ?? null, hasOlder: rows.length === 50, supportsAfter }
  }

  if (supportsAfter) {
    let cursor = anchor
    let collected: ChatMessage[] = []
    try {
      for (;;) {
        const page = await get(`?after=${cursor.id}`)
        // Older FastAPI routes silently ignore unknown query parameters. Their
        // descending / inclusive response must never be treated as a delta.
        if (page.some((row, i) => compareMessages(row, cursor) <= 0 || (i > 0 && compareMessages(page[i - 1]!, row) >= 0))) break
        collected = mergeMessages(collected, page)
        if (page.length) cursor = page.at(-1)!
        if (page.length < 50) return { messages: collected, through: cursor, supportsAfter: true }
      }
    } catch (error) {
      if (!(error instanceof ApiError) || ![400, 404, 422].includes(error.status)) throw error
    }
  }

  const latest = await get()
  let page = mergeMessages([], latest)
  let collected = page
  const through = page.at(-1)
  // Walk backwards to the last REST checkpoint. A socket message or send
  // response never moves that checkpoint past an unfilled history gap.
  while (page.length === 50 && compareMessages(page[0]!, anchor) > 0) {
    const previous = await get(`?before=${page[0]!.id}`)
    const ordered = mergeMessages([], previous)
    if (ordered.length && compareMessages(ordered[0]!, page[0]!) >= 0) {
      throw new ApiError({ code: 'MALFORMED_RESPONSE', status: 200, message: 'Could not advance message history.' })
    }
    collected = mergeMessages(collected, ordered)
    page = ordered
  }
  return {
    messages: collected,
    through: through && compareMessages(through, anchor) > 0 ? through : anchor,
    supportsAfter: false,
  }
}
