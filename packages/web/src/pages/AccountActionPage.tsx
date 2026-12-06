import { useEffect, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { api } from '@/lib/api'
import { useAuthStore } from '@/stores/auth'
import { Alert, Button, Card, Input } from '@/components/ui'
import { validatePassword } from '@/lib/validation'

type Action = 'verify' | 'forgot' | 'reset' | 'email_change'
const headings: Record<Action, string> = { verify: 'Verify email', forgot: 'Reset your password', reset: 'Choose a new password', email_change: 'Confirm email change' }
export default function AccountActionPage({ action }: { action: Action }) {
  const [token] = useState(() => {
    const value = new URLSearchParams(window.location.hash.slice(1)).get('token') ?? ''
    return value
  })
  useEffect(() => {
    if (window.location.hash) window.history.replaceState(null, '', window.location.pathname)
  }, [])
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [done, setDone] = useState(false)
  const requestEmail = action === 'forgot' || (action === 'verify' && !token)
  async function submit(event: FormEvent) {
    event.preventDefault()
    setError(''); setMessage('')
    if (action === 'reset') {
      const validation = validatePassword(password)
      if (validation) { setError(validation); return }
      if (password !== confirm) { setError('Passwords do not match.'); return }
    }
    setBusy(true)
    try {
      if (requestEmail) {
        const result = await api.post<{ message: string }>(action === 'forgot' ? '/auth/forgot-password' : '/auth/verification-email', { email: email.trim() })
        setMessage(result.message)
      } else {
        if (!token) throw new Error('Open the link from your email, or request a new link.')
        const path = { verify: '/auth/verify-email', reset: '/auth/reset-password', email_change: '/auth/confirm-email-change', forgot: '' }[action]
        await api.post(path, action === 'reset' ? { token, new_password: password } : { token })
        if (action !== 'verify') await useAuthStore.getState().logout()
        setMessage(action === 'verify' ? 'Email verified. You can now log in.' : 'Account updated. Sign in again with your current email and password.')
        setPassword(''); setConfirm(''); setDone(true)
      }
    } catch (e) { setError(e instanceof Error ? e.message : 'Could not complete the request.') }
    finally { setBusy(false) }
  }
  return <Card className="w-full space-y-4 p-6">
    <h1 className="text-2xl font-bold">{headings[action]}</h1>
    {message && <Alert tone="success">{message}</Alert>}
    {error && <Alert tone="danger">{error}</Alert>}
    {!done && <form onSubmit={(e) => void submit(e)} className="space-y-4">
      {requestEmail && <Input label="Email" type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />}
      {action === 'reset' && <>
        <Input label="New password" type="password" autoComplete="new-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
        <Input label="Confirm new password" type="password" autoComplete="new-password" required value={confirm} onChange={(e) => setConfirm(e.target.value)} />
      </>}
      <Button type="submit" disabled={busy || (!requestEmail && !token)}>{requestEmail ? 'Send email' : 'Confirm'}</Button>
    </form>}
    {!requestEmail && !token && <p role="alert">Open the link from your email, or request a new link.</p>}
    <div className="flex flex-wrap gap-4 text-brand-strong">
      <Link to="/login">Log in</Link>
      <Link to="/verify-email">Resend verification email</Link>
      {action === 'reset' && <Link to="/forgot-password">Request password reset</Link>}
    </div>
  </Card>
}
