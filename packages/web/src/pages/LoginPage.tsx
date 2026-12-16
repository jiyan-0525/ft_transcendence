import { useState } from 'react'
import type { ChangeEvent, FormEvent } from 'react'
import { Link, useLocation, useSearchParams } from 'react-router-dom'
import { Alert, Button, Card, Input } from '@/components/ui'
import GitHubButton from '@/components/auth/GitHubButton'
import { useMocks } from '@/lib/auth'
import { ApiError } from '@/lib/api'
import { validateEmail } from '@/lib/validation'
import { useAuthStore } from '@/stores/auth'

type LoginValues = {
  email: string
  password: string
}

type LoginErrors = Partial<Record<keyof LoginValues, string>>

const emptyValues: LoginValues = { email: '', password: '' }

/** OAuth callback failures arrive as ?oauth_error=<code>; keep copy in sync with app/oauth.py. */
const OAUTH_ERROR_MESSAGES: Record<string, string> = {
  cancelled: 'GitHub sign-in was cancelled. You can try again when you are ready.',
  invalid_state: 'That GitHub sign-in link was invalid or expired. Please start again from this page.',
  provider_error: 'GitHub sign-in failed. Please try again in a moment.',
  not_configured: 'GitHub sign-in is not available right now.',
  no_verified_email:
    'Your GitHub account has no verified email we can use. Add and verify an email on GitHub, then try again.',
  email_taken_link_required:
    'An account with this email already exists. Sign in with your password first, then link GitHub from Settings.',
  already_linked: 'That GitHub account is already linked to another account. Sign in with that account instead.',
  account_inactive: 'That account is not active. Sign in with email and password or contact an administrator.',
}

/**
 * LoginPage — the sign-in form for /login.
 *
 * On success the store becomes authenticated and RequireGuest sends the user
 * back to the page they asked for, so this page does not navigate itself.
 */
export default function LoginPage() {
  const login = useAuthStore((state) => state.login)
  const location = useLocation()
  const justRegistered = Boolean(
    (location.state as { registered?: boolean } | null)?.registered,
  )
  const [searchParams] = useSearchParams()
  const oauthError = searchParams.get('oauth_error')
  const oauthErrorMessage = oauthError
    ? (OAUTH_ERROR_MESSAGES[oauthError] ?? 'GitHub sign-in failed. Please try again.')
    : null

  const [values, setValues] = useState<LoginValues>(emptyValues)
  const [errors, setErrors] = useState<LoginErrors>({})
  const [formError, setFormError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const [remember, setRemember] = useState(false)
  const [oauthNotice, setOauthNotice] = useState(false)

  function handleChange(field: keyof LoginValues) {
    return (event: ChangeEvent<HTMLInputElement>) => {
      const { value } = event.target

      setValues((current) => ({ ...current, [field]: value }))
      setErrors((current) => ({ ...current, [field]: undefined }))
      setFormError(null)
    }
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()

    const nextErrors: LoginErrors = {}
    const emailError = validateEmail(values.email)

    if (emailError) nextErrors.email = emailError
    // Login only needs a non-empty password: an existing account may predate
    // the current length rule, which belongs to registration.
    if (!values.password) nextErrors.password = 'Enter your password.'

    setErrors(nextErrors)
    setFormError(null)

    if (Object.keys(nextErrors).length > 0) return

    setSubmitting(true)
    try {
      await login({ email: values.email.trim(), password: values.password, ...(remember ? { remember_me: true } : {}) })
    } catch (error) {
      setFormError(
        error instanceof ApiError
          ? error.message
          : 'Something went wrong. Please try again.',
      )
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <Card className="w-full p-6 sm:p-8">
      <header>
        <p className="text-sm font-medium uppercase tracking-wider text-brand">
          Welcome back
        </p>
        <h1 className="mt-2 font-display text-3xl font-bold tracking-tight text-ink">
          Log in
        </h1>
        <p className="mt-2 text-ink-muted">
          Pick up where you left off with your communities and friends.
        </p>
      </header>

      {justRegistered ? (
        <Alert tone="success" title="Account created" className="mt-6">
          {useMocks ? 'You can log in now.' : 'Check your email to verify your account before logging in.'}
        </Alert>
      ) : null}

      {formError ? (
        <Alert tone="danger" title="Could not log in" className="mt-6">
          {formError}
        </Alert>
      ) : null}

      {oauthErrorMessage ? (
        <Alert tone="danger" title="GitHub sign-in failed" className="mt-6">
          {oauthErrorMessage}
        </Alert>
      ) : null}

      {oauthNotice ? (
        <Alert tone="info" title="GitHub unavailable in mock mode" className="mt-6">
          GitHub sign-in needs the real API. Mock mode has no GitHub authorization
          flow; run with VITE_USE_MOCKS=false to use it.
        </Alert>
      ) : null}

      <form
        noValidate
        onSubmit={handleSubmit}
        className="mt-6 space-y-4"
        aria-label="Log in"
      >
        <Input
          label="Email"
          type="email"
          name="email"
          autoComplete="email"
          placeholder="you@example.com"
          value={values.email}
          onChange={handleChange('email')}
          error={errors.email}
        />

        <Input
          label="Password"
          type="password"
          name="password"
          autoComplete="current-password"
          value={values.password}
          onChange={handleChange('password')}
          error={errors.password}
        />

        <label className="flex items-center gap-2"><input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} />Remember me</label>
        <Button type="submit" fullWidth loading={submitting}>
          Log in
        </Button>
      </form>

      <div className="mt-4 flex flex-wrap gap-4 text-sm text-brand-strong">
        <Link to="/forgot-password">Forgot password?</Link>
        <Link to="/verify-email">Resend verification email</Link>
      </div>
      {(location.state as { accountUpdated?: boolean } | null)?.accountUpdated && <Alert tone="success" className="mt-4">Password updated. Sign in again.</Alert>}
      <div className="my-6 flex items-center gap-3 text-xs font-medium uppercase tracking-wider text-ink-muted">
        <span aria-hidden="true" className="h-px flex-1 bg-line" />
        or
        <span aria-hidden="true" className="h-px flex-1 bg-line" />
      </div>

      <GitHubButton onUnavailable={() => setOauthNotice(true)} />

      <p className="mt-6 text-center text-sm text-ink-muted">
        New here?{' '}
        <Link
          to="/register"
          className="font-semibold text-brand-strong hover:underline"
        >
          Create an account
        </Link>
      </p>
    </Card>
  )
}
