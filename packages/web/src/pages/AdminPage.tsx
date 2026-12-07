import { useEffect, useState, type FormEvent } from 'react'
import { api } from '@/lib/api'
import { useAuthStore } from '@/stores/auth'
import type { UserResponse, UserRole } from '@/types/api'
import { Alert, Button, Card, Input } from '@/components/ui'

const PAGE_SIZE = 20

export default function AdminPage() {
  const me = useAuthStore((s) => s.user?.id)
  const [users, setUsers] = useState<UserResponse[]>([])
  const [query, setQuery] = useState('')
  const [search, setSearch] = useState('')
  const [offset, setOffset] = useState(0)
  const [hasNext, setHasNext] = useState(false)
  const [selected, setSelected] = useState<UserResponse | null>(null)
  const [role, setRole] = useState<UserRole>('USER')
  const [active, setActive] = useState(true)
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [refresh, setRefresh] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    setLoading(true); setHasNext(false); setUsers([]); setError(''); setSelected(null); setPassword('')
    void api.get<UserResponse[]>(`/admin/users?q=${encodeURIComponent(search)}&offset=${offset}&limit=${PAGE_SIZE + 1}`, { signal: controller.signal })
      .then((rows) => {
        if (!controller.signal.aborted) {
          setUsers(rows.slice(0, PAGE_SIZE))
          setHasNext(rows.length > PAGE_SIZE)
        }
      })
      .catch((e: unknown) => { if (!controller.signal.aborted) setError(e instanceof Error ? e.message : 'Could not load users.') })
      .finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [search, offset, refresh])
  function choose(user: UserResponse) { setSelected(user); setRole(user.role); setActive(user.is_active); setPassword(''); setError(''); setMessage('') }
  async function update(event: FormEvent, revoke = false) {
    event.preventDefault()
    if (!selected || busy) return
    setBusy(true); setError(''); setMessage('')
    try {
      if (revoke) await api.post(`/admin/users/${selected.id}/revoke-sessions`, { current_password: password })
      else await api.patch(`/admin/users/${selected.id}`, { role, is_active: active, current_password: password })
      setMessage(revoke ? 'Sessions revoked.' : 'User updated. Changed roles or status require a new login.')
      setPassword(''); setSelected(null); setRefresh((n) => n + 1)
      if (selected.id === me) await useAuthStore.getState().restore()
    } catch (e) { setError(e instanceof Error ? e.message : 'Could not update user.') }
    finally { setBusy(false) }
  }
  return <Card className="space-y-5 p-6">
    <h1 className="text-2xl font-bold">Administration</h1>
    <p className="text-sm text-ink-muted">Manage platform users and roles. Private conversations remain participant-only.</p>
    {error && <Alert tone="danger">{error}</Alert>}
    {message && <Alert tone="success">{message}</Alert>}
    <form onSubmit={(e) => { e.preventDefault(); setSearch(query.trim()); setOffset(0) }} className="flex flex-wrap items-end gap-3">
      <Input label="Find user" value={query} onChange={(e) => setQuery(e.target.value)} />
      <Button type="submit" disabled={busy}>Search</Button>
    </form>
    {loading ? <p role="status">Loading users…</p> : <ul className="space-y-2">
      {users.map((user) => <li key={user.id} className="flex flex-wrap items-center justify-between gap-3 border-b py-2">
        <span><strong>{user.username}</strong> · {user.email} · {user.role} · {user.is_active ? 'Active' : 'Disabled'}</span>
        <Button size="sm" variant="secondary" disabled={busy} onClick={() => choose(user)}>Manage {user.username}</Button>
      </li>)}
    </ul>}
    <div className="flex gap-3">
      <Button variant="secondary" disabled={loading || busy || offset === 0} onClick={() => setOffset((n) => Math.max(0, n - PAGE_SIZE))}>Previous</Button>
      <Button variant="secondary" disabled={loading || busy || !hasNext} onClick={() => setOffset((n) => n + PAGE_SIZE)}>Next</Button>
    </div>
    {selected && <form onSubmit={(e) => void update(e)} className="space-y-3 rounded border border-line p-4">
      <h2 className="font-semibold">Manage {selected.username}</h2>
      <label className="block">Platform role <select aria-label="Platform role" value={role} onChange={(e) => setRole(e.target.value as UserRole)} className="ml-3 rounded border p-2">
        {(['USER', 'MODERATOR', 'ADMIN'] as const).map((value) => <option key={value}>{value}</option>)}
      </select></label>
      <label className="flex gap-2"><input type="checkbox" checked={active} onChange={(e) => setActive(e.target.checked)} />Account active</label>
      <Input label="Your administrator password" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
      <div className="flex flex-wrap gap-3">
        <Button disabled={busy || !password} type="submit">Save user</Button>
        <Button disabled={busy || !password} variant="danger" type="button" onClick={(e) => void update(e, true)}>Revoke sessions</Button>
      </div>
    </form>}
  </Card>
}
