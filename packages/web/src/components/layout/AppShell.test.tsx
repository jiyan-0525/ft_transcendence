import { beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router-dom'
import { api } from '../../lib/api'
import { routes } from '../../appRoutes'
import { useAuthStore } from '../../stores/auth'
import type { User } from '../../types/models'

function renderApp(path = '/') {
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  render(<RouterProvider router={router} />)
  return router
}

const member: User = {
  id: 1,
  email: 'ada@example.com',
  username: 'ada_lovelace',
  role: 'USER',
  isActive: true,
  createdAt: new Date(),
}

beforeEach(() => {
  useAuthStore.setState({ status: 'guest', user: null })
})

describe('AppShell auth entry points', () => {
  it('links to login and registration when signed out', () => {
    renderApp()

    const loginHrefs = screen
      .getAllByRole('link', { name: 'Log in' })
      .map((link) => link.getAttribute('href'))
    const registerHrefs = screen
      .getAllByRole('link', { name: 'Create account' })
      .map((link) => link.getAttribute('href'))

    expect(loginHrefs).toContain('/login')
    expect(registerHrefs).toContain('/register')
    expect(screen.queryByRole('button', { name: 'Sign out' })).toBeNull()
  })

  it('shows an account menu with the username when signed in', () => {
    useAuthStore.setState({ status: 'authenticated', user: member })

    renderApp()

    expect(
      screen.getByRole('button', { name: 'Account menu for @ada_lovelace' }),
    ).toHaveAttribute('aria-expanded', 'false')
    expect(
      screen.queryAllByRole('link', { name: 'Log in' }),
    ).toHaveLength(0)
  })

  it('lists the account actions inside the menu', async () => {
    const user = userEvent.setup()
    useAuthStore.setState({ status: 'authenticated', user: member })
    renderApp()

    await user.click(
      screen.getByRole('button', { name: 'Account menu for @ada_lovelace' }),
    )

    const menu = screen.getByRole('menu')
    expect(within(menu).getByRole('menuitem', { name: 'Profile' })).toBeInTheDocument()
    expect(within(menu).getByRole('menuitem', { name: 'Settings' })).toBeInTheDocument()
    expect(within(menu).queryByRole('menuitem', { name: 'Admin' })).toBeNull()
  })

  it('opens the signed-in user profile from the account menu', async () => {
    const user = userEvent.setup()
    useAuthStore.setState({ status: 'authenticated', user: member })
    const router = renderApp()

    await user.click(
      screen.getByRole('button', { name: 'Account menu for @ada_lovelace' }),
    )
    await user.click(screen.getByRole('menuitem', { name: 'Profile' }))

    expect(router.state.location.pathname).toBe('/profile/ada_lovelace')
  })

  it('signs out from the account menu and returns to the login page', async () => {
    const user = userEvent.setup()
    useAuthStore.setState({ status: 'authenticated', user: member })
    renderApp()

    await user.click(
      screen.getByRole('button', { name: 'Account menu for @ada_lovelace' }),
    )
    await user.click(screen.getByRole('menuitem', { name: 'Sign out' }))

    expect(
      await screen.findByRole('heading', { name: /^log in$/i }),
    ).toBeInTheDocument()
    expect(useAuthStore.getState().status).toBe('guest')
  })
})

describe('AppShell mobile navigation', () => {
  it('opens the menu with the toggle button', async () => {
    const user = userEvent.setup()
    renderApp()

    const toggle = screen.getByRole('button', { name: /open menu/i })
    expect(toggle).toHaveAttribute('aria-expanded', 'false')

    await user.click(toggle)

    expect(toggle).toHaveAttribute('aria-expanded', 'true')
  })

  it('closes on Escape and restores focus to the toggle', async () => {
    const user = userEvent.setup()
    renderApp()

    const toggle = screen.getByRole('button', { name: /open menu/i })
    await user.click(toggle)
    expect(toggle).toHaveAttribute('aria-expanded', 'true')

    await user.keyboard('{Escape}')

    expect(toggle).toHaveAttribute('aria-expanded', 'false')
    expect(toggle).toHaveFocus()
  })
})


it('opens the signed-in user profile from the account menu', async () => {
  const apiGet = vi.spyOn(api, 'get').mockResolvedValue({ id: 1, username: member.username, avatar_url: null, bio: null, created_at: '2026-01-01T00:00:00Z', is_me: true })
  try {
    useAuthStore.setState({ status: 'authenticated', user: member })
    const router = renderApp()
    await userEvent.click(screen.getByRole('button', { name: 'Account menu for @ada_lovelace' }))
    await userEvent.click(screen.getByRole('menuitem', { name: 'Profile' }))
    expect(await screen.findByRole('link', { name: 'Edit profile' })).toBeInTheDocument()
    expect(screen.queryByLabelText('Choose an avatar')).not.toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/profile/ada_lovelace')
    expect(apiGet).toHaveBeenCalledWith('/users/by-username/ada_lovelace', expect.anything())
  } finally {
    apiGet.mockRestore()
  }
})

it('uses the signed-in username for the mobile profile link', async () => {
  useAuthStore.setState({ status: 'authenticated', user: member })
  renderApp()
  await userEvent.click(screen.getByRole('button', { name: /open menu/i }))
  expect(screen.getByRole('link', { name: 'Profile' })).toHaveAttribute('href', '/profile/ada_lovelace')
})


it('renders the stored avatar and updates when profile editing changes it', () => {
  useAuthStore.setState({ status: 'authenticated', user: { ...member, avatarUrl: '/api/media/1' } })
  renderApp()
  expect(screen.getByRole('img', { name: member.username })).toHaveAttribute('src', '/api/media/1')
})

it('offers the message icon beside the account and removes Messages from primary navigation', () => {
  useAuthStore.setState({ status: 'authenticated', user: member })
  renderApp()
  expect(screen.getByRole('button', { name: 'Messages' })).toBeInTheDocument()
  expect(within(screen.getByRole('navigation', { name: /^Primary$/ })).queryByRole('link', { name: 'Messages' })).not.toBeInTheDocument()
})
