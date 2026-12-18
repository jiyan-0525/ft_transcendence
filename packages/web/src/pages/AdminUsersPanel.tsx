import { useEffect, useState, type FormEvent } from 'react'
import { api } from '@/lib/api'
import { useAuthStore } from '@/stores/auth'
import type { UserResponse, UserRole } from '@/types/api'
import { Alert, Button, Card, Input, Modal } from '@/components/ui'

type AdminUser = UserResponse & { bio?: string | null; deleted_at?: string | null }
const PAGE_SIZE = 20

export default function AdminUsersPanel() {
  const me = useAuthStore((s) => s.user?.id)
  const [users, setUsers] = useState<AdminUser[]>([])
  const [query, setQuery] = useState('')
  const [search, setSearch] = useState('')
  const [offset, setOffset] = useState(0)
  const [hasNext, setHasNext] = useState(false)
  const [selected, setSelected] = useState<AdminUser | null>(null)
  const [role, setRole] = useState<UserRole>('USER')
  const [username, setUsername] = useState('')
  const [bio, setBio] = useState('')
  const [email, setEmail] = useState('')
  const [resetAvatar, setResetAvatar] = useState(false)
  const [confirmDelete, setConfirmDelete] = useState(false)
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
    void api.get<AdminUser[]>(`/admin/users?q=${encodeURIComponent(search)}&offset=${offset}&limit=${PAGE_SIZE + 1}`, { signal: controller.signal })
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
  function choose(user: AdminUser) { setSelected(user); setUsername(user.username); setBio(user.bio ?? ''); setEmail(user.email); setResetAvatar(false); setConfirmDelete(false); setRole(user.role); setActive(user.is_active); setPassword(''); setError(''); setMessage('') }
  async function update(event: FormEvent, action: 'save' | 'revoke' | 'delete' = 'save') {
    event.preventDefault()
    if (!selected || busy) return
    setBusy(true); setError(''); setMessage('')
    try {
      if (action === 'delete') await api.delete(`/admin/users/${selected.id}`, { body: JSON.stringify({ current_password: password }) })
      else if (action === 'revoke') await api.post(`/admin/users/${selected.id}/revoke-sessions`, { current_password: password })
      else await api.patch(`/admin/users/${selected.id}`, { role, is_active: active, current_password: password,
        ...(username !== selected.username ? { username } : {}),
        ...(bio !== (selected.bio ?? '') ? { bio } : {}),
        ...(email !== selected.email ? { email } : {}),
        ...(resetAvatar ? { reset_avatar: true } : {}) })
      setMessage(action === 'delete' ? 'Account deleted. Retained history is not erased.' : action === 'revoke' ? 'Sessions revoked.' : 'User updated. Email changes require confirmation at the new address.')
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
        <span><strong>{user.username}</strong> · {user.email} · {user.role} · {user.deleted_at ? 'Deleted' : user.is_active ? 'Active' : 'Disabled'}</span>
        <Button size="sm" variant="secondary" disabled={busy} onClick={() => choose(user)}>Manage {user.username}</Button>
      </li>)}
    </ul>}
    <div className="flex gap-3">
      <Button variant="secondary" disabled={loading || busy || offset === 0} onClick={() => setOffset((n) => Math.max(0, n - PAGE_SIZE))}>Previous</Button>
      <Button variant="secondary" disabled={loading || busy || !hasNext} onClick={() => setOffset((n) => n + PAGE_SIZE)}>Next</Button>
    </div>
    {selected && <form onSubmit={(e) => void update(e)} className="space-y-3 rounded border border-line p-4">
      <h2 className="font-semibold">Manage {selected.username}</h2>
      {selected.deleted_at ? <p>This account was logically deleted and cannot be restored.</p> : <>
      <Input label="Username" required minLength={3} maxLength={50} pattern="[A-Za-z0-9_]+" value={username} onChange={(e) => setUsername(e.target.value)} />
      <Input label="Bio" maxLength={500} value={bio} onChange={(e) => setBio(e.target.value)} />
      <Input label="New email (confirmation required)" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
      <p>The existing email stays valid until the new address is confirmed.</p>
      <label className="flex gap-2"><input type="checkbox" checked={resetAvatar} onChange={(e) => setResetAvatar(e.target.checked)} />Reset avatar to default</label>
      <label className="block">Platform role <select aria-label="Platform role" value={role} onChange={(e) => setRole(e.target.value as UserRole)} className="ml-3 rounded border p-2">
        {(['USER', 'MODERATOR', 'ADMIN'] as const).map((value) => <option key={value}>{value}</option>)}
      </select></label>
      <label className="flex gap-2"><input type="checkbox" checked={active} onChange={(e) => setActive(e.target.checked)} />Account active</label>
      <Input label="Your administrator password" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
      <div className="flex flex-wrap gap-3">
        <Button disabled={busy || !password} type="submit">Save user</Button>
        <Button disabled={busy || !password} variant="danger" type="button" onClick={(e) => void update(e, 'revoke')}>Revoke sessions</Button>
        <Button disabled={busy || !password} variant="danger" type="button" onClick={() => setConfirmDelete(true)}>Delete account</Button>
      </div>
      <Modal open={confirmDelete} title="Confirm account deletion" onClose={() => { if (!busy) setConfirmDelete(false) }}>
        <p>Delete {selected.username}? Login is revoked and public content is hidden. History and audit records are retained. This cannot be undone here.</p>
        <Button type="button" variant="danger" disabled={busy || !password} onClick={(e) => void update(e, 'delete')}>Confirm delete account</Button>
        <Button type="button" variant="secondary" onClick={() => setConfirmDelete(false)}>Cancel</Button>
      </Modal>
      </>}
    </form>}
  </Card>
}
