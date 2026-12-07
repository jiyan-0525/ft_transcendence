import { useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '@/lib/api'
import { useAuthStore } from '@/stores/auth'
import { Alert, Button, Card, Input } from '@/components/ui'
import { validatePassword } from '@/lib/validation'

export default function SettingsPage() {
  const user = useAuthStore((s) => s.user)
  const navigate = useNavigate()
  const [email, setEmail] = useState('')
  const [emailPassword, setEmailPassword] = useState('')
  const [current, setCurrent] = useState('')
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  async function changeEmail(e: FormEvent) {
    e.preventDefault(); setBusy(true); setError(''); setMessage('')
    try {
      const result = await api.post<{ message: string }>('/auth/change-email', { email: email.trim(), current_password: emailPassword })
      setMessage(result.message); setEmailPassword('')
    } catch (e) { setError(e instanceof Error ? e.message : 'Could not request email change.') }
    finally { setBusy(false) }
  }
  async function changePassword(e: FormEvent) {
    e.preventDefault(); setError(''); setMessage('')
    const validation = validatePassword(password)
    if (validation) { setError(validation); return }
    if (password !== confirm) { setError('Passwords do not match.'); return }
    setBusy(true)
    try {
      await api.post('/auth/change-password', { current_password: current, new_password: password })
      useAuthStore.getState().clearSession()
      navigate('/login', { replace: true, state: { accountUpdated: true } })
    } catch (e) { setError(e instanceof Error ? e.message : 'Could not change password.') }
    finally { setBusy(false) }
  }
  return <Card className="space-y-6 p-6">
    <h1 className="text-2xl font-bold">Settings</h1>
    <p>Current email: {user?.email}</p>
    <p>{user?.emailVerified ? 'Email verified' : 'Email not verified'}</p>
    {message && <Alert tone="success">{message}</Alert>}
    {error && <Alert tone="danger">{error}</Alert>}
    <form onSubmit={(e) => void changeEmail(e)} className="space-y-3 border-t border-line pt-4">
      <h2 className="text-lg font-semibold">Change email</h2>
      <p className="text-sm text-ink-muted">Your current address stays active until you confirm the new address. Confirmation signs you out on all devices.</p>
      <Input label="New email" type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
      <Input label="Current password for email change" type="password" autoComplete="current-password" required value={emailPassword} onChange={(e) => setEmailPassword(e.target.value)} />
      <Button disabled={busy} type="submit">Send confirmation email</Button>
    </form>
    <form onSubmit={(e) => void changePassword(e)} className="space-y-3 border-t border-line pt-4">
      <h2 className="text-lg font-semibold">Change password</h2>
      <p className="text-sm text-ink-muted">Changing your password signs you out on all devices.</p>
      <Input label="Current password" type="password" autoComplete="current-password" required value={current} onChange={(e) => setCurrent(e.target.value)} />
      <Input label="New password" type="password" autoComplete="new-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
      <Input label="Confirm new password" type="password" autoComplete="new-password" required value={confirm} onChange={(e) => setConfirm(e.target.value)} />
      <Button disabled={busy} type="submit">Change password</Button>
    </form>
  </Card>
}
