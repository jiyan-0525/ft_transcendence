import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { api } from '@/lib/api'
import { authClient } from '@/lib/auth'
import { wsClient } from '@/lib/ws'
import { useAuthStore } from '@/stores/auth'
import AccountActionPage from './AccountActionPage'
import SettingsPage from './SettingsPage'
import AdminPage from './AdminPage'
import LoginPage from './LoginPage'

const me = { id: 1, username: 'alice', email: 'alice@example.com', role: 'ADMIN' as const, isActive: true, emailVerified: true, createdAt: new Date() }
beforeEach(() => { useAuthStore.setState({ status: 'authenticated', user: me }); window.history.replaceState(null, '', '/') })
afterEach(() => { vi.restoreAllMocks(); window.history.replaceState(null, '', '/') })

it('takes verification token from fragment, clears URL and waits for explicit confirmation', async () => {
  window.history.replaceState(null, '', '/verify-email#token=private-one-use-token')
  const post = vi.spyOn(api, 'post').mockResolvedValue(undefined)
  render(<MemoryRouter><AccountActionPage action="verify" /></MemoryRouter>)
  expect(window.location.hash).toBe('')
  expect(post).not.toHaveBeenCalled()
  await userEvent.click(screen.getByRole('button', { name: 'Confirm' }))
  expect(post).toHaveBeenCalledWith('/auth/verify-email', { token: 'private-one-use-token' })
  expect(await screen.findByText('Email verified. You can now log in.')).toBeInTheDocument()
})

it('forgot password shows the generic server response', async () => {
  const post = vi.spyOn(api, 'post').mockResolvedValue({ message: 'If an eligible account exists, check your email.' })
  render(<MemoryRouter><AccountActionPage action="forgot" /></MemoryRouter>)
  await userEvent.type(screen.getByLabelText('Email'), 'any@example.com')
  await userEvent.click(screen.getByRole('button', { name: 'Send email' }))
  expect(post).toHaveBeenCalledWith('/auth/forgot-password', { email: 'any@example.com' })
  expect(await screen.findByText(/If an eligible account exists/)).toBeInTheDocument()
})

it('reset validates confirmation and clears the session without a redundant logout request', async () => {
  const logout = vi.spyOn(authClient, 'logout').mockRejectedValue(new Error('Logout unavailable'))
  const disconnect = vi.spyOn(wsClient, 'disconnect')
  window.history.replaceState(null, '', '/reset-password#token=private-reset-token')
  const post = vi.spyOn(api, 'post').mockResolvedValue(undefined)
  render(<MemoryRouter><AccountActionPage action="reset" /></MemoryRouter>)
  await userEvent.type(screen.getByLabelText('New password'), 'Bb2!new-password')
  await userEvent.type(screen.getByLabelText('Confirm new password'), 'Mismatch1!')
  await userEvent.click(screen.getByRole('button', { name: 'Confirm' }))
  expect(await screen.findByText('Passwords do not match.')).toBeInTheDocument()
  expect(post).not.toHaveBeenCalled()
  await userEvent.clear(screen.getByLabelText('Confirm new password'))
  await userEvent.type(screen.getByLabelText('Confirm new password'), 'Bb2!new-password')
  await userEvent.click(screen.getByRole('button', { name: 'Confirm' }))
  expect(await screen.findByText(/Account updated/)).toBeInTheDocument()
  expect(post).toHaveBeenCalledWith('/auth/reset-password', { token: 'private-reset-token', new_password: 'Bb2!new-password' })
  expect(useAuthStore.getState()).toMatchObject({ status: 'guest', user: null })
  expect(disconnect).toHaveBeenCalled()
  expect(logout).not.toHaveBeenCalled()
  expect(post).toHaveBeenCalledTimes(1)
})

it('Settings requests email confirmation while keeping the current address visible', async () => {
  const post = vi.spyOn(api, 'post').mockResolvedValue({ message: 'Check the new address. Your current email stays active.' })
  render(<MemoryRouter><SettingsPage /></MemoryRouter>)
  await userEvent.type(screen.getByLabelText('New email'), 'new@example.com')
  await userEvent.type(screen.getByLabelText('Current password for email change'), 'Aa1!aaaa')
  await userEvent.click(screen.getByRole('button', { name: 'Send confirmation email' }))
  expect(post).toHaveBeenCalledWith('/auth/change-email', { email: 'new@example.com', current_password: 'Aa1!aaaa' })
  expect(await screen.findByText(/Check the new address/)).toBeInTheDocument()
  expect(screen.getByText('Current email: alice@example.com')).toBeInTheDocument()
})

it('Settings changes password and clears local auth without another logout request', async () => {
  const logout = vi.spyOn(authClient, 'logout').mockRejectedValue(new Error('Logout unavailable'))
  const post = vi.spyOn(api, 'post').mockResolvedValue(undefined)
  render(<MemoryRouter initialEntries={['/settings']}><Routes>
    <Route path="/settings" element={<SettingsPage />} /><Route path="/login" element={<p>Sign in again</p>} />
  </Routes></MemoryRouter>)
  await userEvent.type(screen.getByLabelText('Current password'), 'Aa1!aaaa')
  await userEvent.type(screen.getByLabelText('New password'), 'Bb2!new-password')
  await userEvent.type(screen.getByLabelText('Confirm new password'), 'Bb2!new-password')
  await userEvent.click(screen.getByRole('button', { name: 'Change password' }))
  expect(await screen.findByText('Sign in again')).toBeInTheDocument()
  expect(post).toHaveBeenCalledWith('/auth/change-password', { current_password: 'Aa1!aaaa', new_password: 'Bb2!new-password' })
  expect(logout).not.toHaveBeenCalled()
  expect(useAuthStore.getState()).toMatchObject({ status: 'guest', user: null })
  expect(post).toHaveBeenCalledTimes(1)
})

it('Administration sends role, active state and administrator password to the protected API', async () => {
  vi.spyOn(api, 'get').mockResolvedValue([{ id: 2, username: 'bob', email: 'bob@example.com', role: 'USER', is_active: true }])
  const patch = vi.spyOn(api, 'patch').mockResolvedValue({})
  render(<MemoryRouter><AdminPage /></MemoryRouter>)
  await userEvent.click(await screen.findByRole('button', { name: 'Manage bob' }))
  await userEvent.selectOptions(screen.getByLabelText('Platform role'), 'MODERATOR')
  await userEvent.type(screen.getByLabelText('Your administrator password'), 'Aa1!aaaa')
  await userEvent.click(screen.getByRole('button', { name: 'Save user' }))
  expect(patch).toHaveBeenCalledWith('/admin/users/2', { role: 'MODERATOR', is_active: true, current_password: 'Aa1!aaaa' })
  expect(await screen.findByText(/User updated/)).toBeInTheDocument()
})

it('Remember me is passed to the login request only when selected', async () => {
  const original = useAuthStore.getState().login
  const login = vi.fn().mockResolvedValue(undefined)
  useAuthStore.setState({ status: 'guest', user: null, login })
  try {
    render(<MemoryRouter><LoginPage /></MemoryRouter>)
    await userEvent.type(screen.getByLabelText('Email'), 'alice@example.com')
    await userEvent.type(screen.getByLabelText('Password'), 'Aa1!aaaa')
    await userEvent.click(screen.getByLabelText('Remember me'))
    await userEvent.click(screen.getByRole('button', { name: 'Log in' }))
    expect(login).toHaveBeenCalledWith({ email: 'alice@example.com', password: 'Aa1!aaaa', remember_me: true })
  } finally { useAuthStore.setState({ login: original }) }
})


it('email confirmation clears local auth and disconnects realtime without a logout request', async () => {
  window.history.replaceState(null, '', '/confirm-email-change#token=private-email-change-token')
  const logout = vi.spyOn(authClient, 'logout').mockRejectedValue(new Error('Logout unavailable'))
  const disconnect = vi.spyOn(wsClient, 'disconnect')
  const post = vi.spyOn(api, 'post').mockResolvedValue(undefined)
  render(<MemoryRouter><AccountActionPage action="email_change" /></MemoryRouter>)
  await userEvent.click(screen.getByRole('button', { name: 'Confirm' }))
  expect(await screen.findByText(/Account updated/)).toBeInTheDocument()
  expect(post).toHaveBeenCalledWith('/auth/confirm-email-change', { token: 'private-email-change-token' })
  expect(post).toHaveBeenCalledTimes(1)
  expect(logout).not.toHaveBeenCalled()
  expect(disconnect).toHaveBeenCalled()
  expect(useAuthStore.getState()).toMatchObject({ status: 'guest', user: null })
})

it.each([20, 21, 40])('admin pagination finds the last page with %i users', async (count) => {
  const rows = Array.from({ length: count }, (_, i) => ({
    id: i + 1, username: `user${i + 1}`, email: `user${i + 1}@example.com`,
    role: 'USER', is_active: true, email_verified: true,
    public_id: `SN-${i + 1}`, created_at: '2026-12-07T10:00:00Z', avatar_url: null,
  }))
  const get = vi.spyOn(api, 'get').mockImplementation(async (path) => {
    const params = new URL(String(path), 'https://testserver').searchParams
    const offset = Number(params.get('offset'))
    const limit = Number(params.get('limit'))
    return rows.slice(offset, offset + limit)
  })
  render(<MemoryRouter><AdminPage /></MemoryRouter>)
  await screen.findByRole('button', { name: 'Manage user1' })
  expect(get).toHaveBeenCalledWith('/admin/users?q=&offset=0&limit=21', expect.anything())
  expect(screen.getAllByRole('button', { name: /^Manage user/ })).toHaveLength(20)
  expect(screen.queryByRole('button', { name: 'Manage user21' })).not.toBeInTheDocument()
  const next = screen.getByRole('button', { name: 'Next' })
  if (count === 20) {
    expect(next).toBeDisabled()
  } else {
    expect(next).toBeEnabled()
    await userEvent.click(next)
    await screen.findByRole('button', { name: 'Manage user21' })
    expect(get).toHaveBeenLastCalledWith('/admin/users?q=&offset=20&limit=21', expect.anything())
    expect(screen.getAllByRole('button', { name: /^Manage user/ })).toHaveLength(count - 20)
    expect(next).toBeDisabled()
    await userEvent.click(screen.getByRole('button', { name: 'Previous' }))
    await screen.findByRole('button', { name: 'Manage user1' })
    expect(screen.getByRole('button', { name: 'Previous' })).toBeDisabled()
    expect(next).toBeEnabled()
  }
})

it('Settings shows the linked GitHub account and unlinks after confirmation', async () => {
  vi.spyOn(authClient, 'oauthStatus').mockResolvedValue({ provider: 'github', linked: true, login: 'fake-gh' })
  const unlink = vi.spyOn(authClient, 'unlinkGitHub').mockResolvedValue(undefined)
  render(<MemoryRouter><SettingsPage /></MemoryRouter>)

  expect(await screen.findByText(/@fake-gh/)).toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'Unlink GitHub' }))
  await userEvent.click(screen.getByRole('button', { name: 'Unlink' }))

  expect(unlink).toHaveBeenCalledTimes(1)
  expect(await screen.findByText('GitHub unlinked.')).toBeInTheDocument()
  expect(screen.getByText(/GitHub not linked/)).toBeInTheDocument()
})

it('Settings shows the backend refusal when unlinking the only sign-in method', async () => {
  vi.spyOn(authClient, 'oauthStatus').mockResolvedValue({ provider: 'github', linked: true, login: 'only-gh' })
  vi.spyOn(authClient, 'unlinkGitHub').mockRejectedValue(new Error('Cannot unlink your only sign-in method.'))
  render(<MemoryRouter><SettingsPage /></MemoryRouter>)

  await userEvent.click(await screen.findByRole('button', { name: 'Unlink GitHub' }))
  await userEvent.click(screen.getByRole('button', { name: 'Unlink' }))

  expect(await screen.findByText('Cannot unlink your only sign-in method.')).toBeInTheDocument()
  expect(screen.getByText(/@only-gh/)).toBeInTheDocument()
})

it('Settings offers to link GitHub when not linked', async () => {
  vi.spyOn(authClient, 'oauthStatus').mockResolvedValue({ provider: 'github', linked: false, login: null })
  render(<MemoryRouter><SettingsPage /></MemoryRouter>)

  expect(await screen.findByText(/GitHub not linked/)).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Link GitHub' })).toBeInTheDocument()
})

it('Settings confirms a successful link from the OAuth callback redirect', async () => {
  vi.spyOn(authClient, 'oauthStatus').mockResolvedValue({ provider: 'github', linked: true, login: 'fake-gh' })
  render(<MemoryRouter initialEntries={['/settings?oauth=linked']}><SettingsPage /></MemoryRouter>)

  expect(await screen.findByText(/GitHub account linked/)).toBeInTheDocument()
})

it('Settings shows an error when the linked-account lookup fails', async () => {
  vi.spyOn(authClient, 'oauthStatus').mockRejectedValue(new Error('Could not load linked accounts.'))
  render(<MemoryRouter><SettingsPage /></MemoryRouter>)

  expect(await screen.findByText('Could not load linked accounts.')).toBeInTheDocument()
  expect(screen.getByRole('heading', { name: 'Settings' })).toBeInTheDocument()
})
