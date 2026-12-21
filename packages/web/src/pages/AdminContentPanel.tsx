import { useEffect, useState, type FormEvent } from 'react'
import { api } from '@/lib/api'
import { Alert, Button, Card, Input, Modal } from '@/components/ui'

type Item = {
  type: string; id: number; text: string; author: { username: string; public_id: string }
  author_deleted: boolean; created_at: string; media_urls: string[]
  action: { method: 'DELETE' | 'POST'; path: string; enabled: boolean }
}
type Page = { items: Item[]; total: number; has_more: boolean }
export default function AdminContentPanel() {
  const [type, setType] = useState('all')
  const [query, setQuery] = useState('')
  const [search, setSearch] = useState('')
  const [page, setPage] = useState(1)
  const [data, setData] = useState<Page | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [refresh, setRefresh] = useState(0)
  const [selected, setSelected] = useState<Item | null>(null)
  const [reason, setReason] = useState('')
  useEffect(() => {
    const controller = new AbortController()
    setLoading(true); setData(null); setError(''); setSelected(null)
    void api.get<Page>(`/admin/content?type=${type}&q=${encodeURIComponent(search)}&page=${page}&limit=20`, { signal: controller.signal })
      .then((result) => { if (!controller.signal.aborted) setData(result) })
      .catch((e: unknown) => { if (!controller.signal.aborted) setError(e instanceof Error ? e.message : 'Could not load content.') })
      .finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [type, search, page, refresh])
  async function remove(event: FormEvent) {
    event.preventDefault()
    if (!selected || busy) return
    setBusy(true); setError('')
    try {
      if (selected.action.method === 'POST') await api.post(selected.action.path, { reason })
      else await api.delete(selected.action.path)
      setSelected(null); setPage(1); setRefresh((n) => n + 1)
    } catch (e) { setError(e instanceof Error ? e.message : 'Could not remove content.') }
    finally { setBusy(false) }
  }
  return <Card className="space-y-4 p-6">
    <h1 className="text-2xl font-bold">Content moderation</h1>
    <p>Review site content. Private conversations and unpublished articles are excluded.</p>
    {error && <Alert tone="danger">{error}</Alert>}
    <form className="flex flex-wrap gap-3" onSubmit={(e) => { e.preventDefault(); setSearch(query.trim()); setPage(1) }}>
      <Input label="Find content" value={query} onChange={(e) => setQuery(e.target.value)} />
      <label>Content type <select value={type} onChange={(e) => { setType(e.target.value); setPage(1) }}>
        {['all', 'post', 'comment', 'article', 'listing', 'event'].map((value) => <option key={value}>{value}</option>)}
      </select></label>
      <Button type="submit" disabled={busy}>Search</Button>
    </form>
    {loading ? <p role="status">Loading content…</p> : <>
      <p>{data?.total ?? 0} results</p>
      {data?.items.length === 0 && <p>No matching content.</p>}
      <ul className="space-y-4">{data?.items.map((item) => <li key={`${item.type}:${item.id}`} className="space-y-2 border-b pb-4">
        <p><strong>{item.type} #{item.id}</strong> · {item.author.username} · {item.author.public_id}{item.author_deleted && ' · Deleted account'}</p>
        <p className="whitespace-pre-wrap break-words">{item.text}</p>
        <div className="flex flex-wrap gap-3">{item.media_urls.map((url) => <img key={url} src={url} alt="Attached content" className="max-h-48 max-w-full" />)}</div>
        <Button variant="danger" disabled={busy || !item.action.enabled} onClick={() => { setSelected(item); setReason('') }}>{item.type === 'event' ? 'Cancel event' : 'Remove content'}</Button>
      </li>)}</ul>
    </>}
    <div className="flex gap-3">
      <Button variant="secondary" disabled={loading || busy || page === 1} onClick={() => setPage((n) => n - 1)}>Previous</Button>
      <Button variant="secondary" disabled={loading || busy || !data?.has_more} onClick={() => setPage((n) => n + 1)}>Next</Button>
    </div>
    {selected && <Modal open title="Confirm content removal" onClose={() => { if (!busy) setSelected(null) }}><form onSubmit={(e) => void remove(e)} className="space-y-3">
      <p>{selected.type === 'event' ? 'Cancel this event and notify its participants and organizer?' : 'Permanently remove this content using its existing delete endpoint?'}</p>
      {selected.type === 'event' && <Input label="Moderation reason" required maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} />}
      <Button type="submit" variant="danger" disabled={busy || (selected.type === 'event' && !reason.trim())}>Confirm removal</Button>
      <Button type="button" variant="secondary" disabled={busy} onClick={() => setSelected(null)}>Cancel</Button>
    </form></Modal>}
  </Card>
}
