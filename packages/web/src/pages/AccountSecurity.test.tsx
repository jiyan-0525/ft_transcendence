import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { api } from '@/lib/api'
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

it('reset validates confirmation before submitting the token and signs out after success', async () => {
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
  expect(useAuthStore.getState().status).toBe('guest')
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

it('Settings changes password and returns to login after revocation', async () => {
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
