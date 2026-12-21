import { afterEach, expect, it, vi } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { api } from '@/lib/api'
import { useAuthStore } from '@/stores/auth'
import AdminPage from './AdminPage'
import RequireStaff from '@/routes/RequireStaff'

const me = { id: 1, username: 'staff', email: 'staff@example.com', role: 'MODERATOR' as const, isActive: true, createdAt: new Date() }
const content = { items: [{ type: 'post', id: 3, text: '<script>unsafe text</script>', author: { username: 'bob', public_id: 'SN-123' }, author_deleted: false,
  created_at: '', media_urls: [], action: { method: 'DELETE', path: '/posts/3', enabled: true } }], total: 1, has_more: false }
afterEach(() => vi.restoreAllMocks())
function open(role: 'USER' | 'MODERATOR' | 'ADMIN') {
  useAuthStore.setState({ status: 'authenticated', user: { ...me, role } })
  render(<MemoryRouter><RequireStaff><AdminPage /></RequireStaff></MemoryRouter>)
}

it('moderators can enter content management without fetching user emails', async () => {
  const get = vi.spyOn(api, 'get').mockResolvedValue(content)
  open('MODERATOR')
  expect(await screen.findByText('Content moderation')).toBeInTheDocument()
  expect(await screen.findByText('<script>unsafe text</script>')).toBeInTheDocument()
  expect(screen.queryByText('Find user')).not.toBeInTheDocument()
  expect(get.mock.calls.every(([path]) => path.startsWith('/admin/content?'))).toBe(true)
})
it('ordinary users cannot enter or fetch administrative data', () => {
  const get = vi.spyOn(api, 'get')
  open('USER')
  expect(screen.getByText('Access denied')).toBeInTheDocument()
  expect(get).not.toHaveBeenCalled()
})
it('moderation waits for confirmation then calls the existing domain delete endpoint', async () => {
  vi.spyOn(api, 'get').mockResolvedValue(content)
  const remove = vi.spyOn(api, 'delete').mockResolvedValue(undefined)
  open('MODERATOR')
  await userEvent.click(await screen.findByRole('button', { name: 'Remove content' }))
  expect(remove).not.toHaveBeenCalled()
  expect(screen.getByRole('dialog', { name: 'Confirm content removal' })).toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'Confirm removal' }))
  await waitFor(() => expect(remove).toHaveBeenCalledWith('/posts/3'))
})
it('administrator edits profile and sends email as a confirmation request', async () => {
  vi.spyOn(api, 'get').mockResolvedValue([{ id: 2, username: 'bob', email: 'bob@example.com', role: 'USER', is_active: true, bio: 'Old' }])
  const patch = vi.spyOn(api, 'patch').mockResolvedValue({})
  open('ADMIN')
  await userEvent.click(await screen.findByRole('button', { name: 'Manage bob' }))
  await userEvent.clear(screen.getByLabelText('Bio'))
  await userEvent.type(screen.getByLabelText('Bio'), 'Updated bio')
  await userEvent.clear(screen.getByLabelText('New email (confirmation required)'))
  await userEvent.type(screen.getByLabelText('New email (confirmation required)'), 'new@example.com')
  await userEvent.type(screen.getByLabelText('Your administrator password'), 'Aa1!aaaa')
  await userEvent.click(screen.getByRole('button', { name: 'Save user' }))
  expect(patch).toHaveBeenCalledWith('/admin/users/2', { role: 'USER', is_active: true, bio: 'Updated bio', email: 'new@example.com', current_password: 'Aa1!aaaa' })
})
it('deleting an account requires password and separate confirmation', async () => {
  vi.spyOn(api, 'get').mockResolvedValue([{ id: 2, username: 'bob', email: 'bob@example.com', role: 'USER', is_active: true }])
  const remove = vi.spyOn(api, 'delete').mockResolvedValue(undefined)
  open('ADMIN')
  await userEvent.click(await screen.findByRole('button', { name: 'Manage bob' }))
  expect(screen.getByRole('button', { name: 'Delete account' })).toBeDisabled()
  await userEvent.type(screen.getByLabelText('Your administrator password'), 'Aa1!aaaa')
  await userEvent.click(screen.getByRole('button', { name: 'Delete account' }))
  expect(remove).not.toHaveBeenCalled()
  await userEvent.click(screen.getByRole('button', { name: 'Confirm delete account' }))
  expect(remove).toHaveBeenCalledWith('/admin/users/2', { body: JSON.stringify({ current_password: 'Aa1!aaaa' }) })
})
