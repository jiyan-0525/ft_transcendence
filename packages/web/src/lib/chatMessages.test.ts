import { afterEach, expect, it, vi } from 'vitest'
import { api } from './api'
import { mergeMessages, messageFrame, syncMessages, type ChatMessage } from './chatMessages'
const row = (id: number): ChatMessage => ({ id, conversation_id: 7, sender_id: 2, body: String(id), created_at: new Date(1700000000000 + id * 1000).toISOString() })
afterEach(() => vi.restoreAllMocks())
it('recovers all pages using the forward cursor', async () => {
  const rows = Array.from({ length: 104 }, (_, i) => row(i + 2))
  const get = vi.spyOn(api, 'get').mockImplementation(async <T,>(path: string) => rows.filter((m) => m.id > Number(new URLSearchParams(path.split('?')[1]).get('after'))).slice(0, 50) as T)
  const result = await syncMessages('7', row(1), new AbortController().signal, true)
  expect(result.messages).toEqual(rows); expect(result.through?.id).toBe(105); expect(get).toHaveBeenCalledTimes(3)
})
it('recovers more than 50 missed messages when the old server ignores after', async () => {
  const rows = Array.from({ length: 121 }, (_, i) => row(i + 1))
  vi.spyOn(api, 'get').mockImplementation(async <T,>(path: string) => {
    const before = new URLSearchParams(path.split('?')[1]).get('before')
    return rows.filter((m) => !before || m.id < Number(before)).slice(-50).reverse() as T
  })
  const result = await syncMessages('7', row(1), new AbortController().signal, true)
  expect(result.supportsAfter).toBe(false); expect(result.messages).toEqual(rows); expect(result.through?.id).toBe(121)
})
it('fails safely if backward pagination cannot advance', async () => {
  vi.spyOn(api, 'get').mockResolvedValue(Array.from({ length: 50 }, (_, i) => row(i + 10)).reverse())
  await expect(syncMessages('7', row(1), new AbortController().signal, false)).rejects.toThrow('Could not advance')
})
it('deduplicates messages and rejects mismatched conversation frames', () => {
  expect(mergeMessages([row(2)], [row(3), row(2), row(1)]).map((m) => m.id)).toEqual([1, 2, 3])
  expect(messageFrame({ conversationId: 8, message: row(1) })).toBeNull()
  expect(messageFrame({ conversationId: 7, message: row(1) })?.conversationId).toBe('7')
})
it('does not apply an aborted history response', async () => {
  const controller = new AbortController()
  vi.spyOn(api, 'get').mockImplementation(async <T,>() => { controller.abort(); return [row(1)] as T })
  await expect(syncMessages('7', null, controller.signal, true)).rejects.toThrow()
})
