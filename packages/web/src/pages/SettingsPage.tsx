import { useEffect, useState, type FormEvent } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { api } from '@/lib/api'
import { authClient, useMocks, type OAuthStatus } from '@/lib/auth'
import { useAuthStore } from '@/stores/auth'
import { Alert, Button, Card, Input, Modal } from '@/components/ui'
import { validatePassword } from '@/lib/validation'

const OAUTH_PARAM_ERRORS: Record<string, string> = {
  already_linked: 'That GitHub account is already linked to another account.',
  invalid_state: 'That GitHub linking attempt was invalid or expired. Please try linking again.',
  provider_error: 'GitHub linking failed. Please try again in a moment.',
  not_configured: 'GitHub sign-in is not available right now.',
  cancelled: 'GitHub linking was cancelled.',
}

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
  const [searchParams] = useSearchParams()
  const linkedParam = searchParams.get('oauth') === 'linked'
  const oauthParamError = searchParams.get('oauth_error')
  const [oauthStatus, setOauthStatus] = useState<OAuthStatus | null>(null)
  const [oauthError, setOauthError] = useState('')
  const [oauthMessage, setOauthMessage] = useState('')
  const [oauthMockNotice, setOauthMockNotice] = useState(false)
  const [confirmUnlink, setConfirmUnlink] = useState(false)
  const [unlinkBusy, setUnlinkBusy] = useState(false)

  useEffect(() => {
    let cancelled = false
    authClient.oauthStatus()
      .then((status) => { if (!cancelled) setOauthStatus(status) })
      .catch((e: unknown) => {
        if (!cancelled) setOauthError(e instanceof Error ? e.message : 'Could not check linked accounts.')
      })
    return () => { cancelled = true }
  }, [])

  function handleLinkGitHub() {
    if (useMocks) {
      setOauthMockNotice(true)
      return
    }
    window.location.assign('/api/auth/oauth/github/start?mode=link')
  }

  async function handleUnlink() {
    if (unlinkBusy) return
    setUnlinkBusy(true); setOauthError(''); setOauthMessage('')
    try {
      await authClient.unlinkGitHub()
      setOauthStatus({ provider: 'github', linked: false, login: null })
      setOauthMessage('GitHub unlinked.')
      setConfirmUnlink(false)
    } catch (e: unknown) {
      setConfirmUnlink(false)
      setOauthError(e instanceof Error ? e.message : 'Could not unlink GitHub.')
    } finally {
      setUnlinkBusy(false)
    }
  }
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
    <section aria-label="Linked accounts" className="space-y-3 border-t border-line pt-4">
      <h2 className="text-lg font-semibold">Linked accounts</h2>
      {linkedParam && <Alert tone="success">GitHub account linked. You can sign in with GitHub from now on.</Alert>}
      {oauthParamError && (
        <Alert tone="danger">
          {OAUTH_PARAM_ERRORS[oauthParamError] ?? 'GitHub linking failed. Please try again.'}
        </Alert>
      )}
      {oauthMockNotice && (
        <Alert tone="info">GitHub linking needs the real API. Mock mode has no GitHub authorization flow.</Alert>
      )}
      {oauthError && <Alert tone="danger">{oauthError}</Alert>}
      {oauthMessage && <Alert tone="success">{oauthMessage}</Alert>}
      {oauthStatus === null && !oauthError ? (
        <p role="status">Checking linked accounts…</p>
      ) : oauthStatus?.linked ? (
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p>GitHub: <strong>@{oauthStatus.login}</strong> linked</p>
          <Button variant="danger" size="sm" onClick={() => setConfirmUnlink(true)}>Unlink GitHub</Button>
        </div>
      ) : (
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p>GitHub not linked. Link it to sign in with GitHub as well as your password.</p>
          <Button variant="secondary" onClick={handleLinkGitHub}>Link GitHub</Button>
        </div>
      )}
    </section>
    <Modal
      open={confirmUnlink}
      title="Unlink GitHub?"
      description="You will no longer be able to sign in with this GitHub account."
      onClose={() => setConfirmUnlink(false)}
      footer={(
        <>
          <Button variant="secondary" onClick={() => setConfirmUnlink(false)}>Cancel</Button>
          <Button variant="danger" loading={unlinkBusy} onClick={() => void handleUnlink()}>Unlink</Button>
        </>
      )}
    >
      <p>Your password sign-in stays available. You can link GitHub again at any time from this page.</p>
    </Modal>
  </Card>
}
