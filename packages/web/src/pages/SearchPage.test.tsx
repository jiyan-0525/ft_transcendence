import { beforeEach, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { api } from '@/lib/api'
import SearchPage from './SearchPage'

beforeEach(() => {
  vi.restoreAllMocks()
})

function renderSearch(initialEntry = '/search') {
  return render(
    <MemoryRouter initialEntries={[initialEntry]}>
      <SearchPage />
    </MemoryRouter>,
  )
}

it('renders search results and updates query on submit', async () => {
  const get = vi.spyOn(api, 'get').mockResolvedValue({
    items: [
      {
        type: 'article',
        id: 5,
        title: 'Hello World',
        snippet: 'First article summary',
        author_username: 'alice',
        url: '/blog/5',
        created_at: '2026-12-20T10:00:00Z',
        meta: { slug: 'hello-world', tags: 'intro' },
      },
    ],
    total: 1,
    limit: 20,
    offset: 0,
    has_more: false,
  })

  renderSearch()
  expect(await screen.findByRole('link', { name: 'Hello World' })).toHaveAttribute('href', '/blog/5')
  expect(screen.getByText('1 result')).toBeInTheDocument()

  fireEvent.change(screen.getByLabelText('Search keywords'), { target: { value: 'hello' } })
  fireEvent.click(screen.getByRole('button', { name: 'Search' }))

  await waitFor(() => expect(get).toHaveBeenLastCalledWith('/search?q=hello&type=all&sort=recent&limit=20&offset=0'))
})

it('filters by type and sort order', async () => {
  const get = vi.spyOn(api, 'get').mockResolvedValue({
    items: [],
    total: 0,
    limit: 20,
    offset: 0,
    has_more: false,
  })

  renderSearch()
  expect(await screen.findByText('No matching results found.')).toBeInTheDocument()

  fireEvent.click(screen.getByRole('tab', { name: 'Events' }))
  await waitFor(() => expect(get).toHaveBeenLastCalledWith('/search?type=events&sort=recent&limit=20&offset=0'))

  fireEvent.change(screen.getByLabelText('Sort results'), { target: { value: 'oldest' } })
  await waitFor(() => expect(get).toHaveBeenLastCalledWith('/search?type=events&sort=oldest&limit=20&offset=0'))

  fireEvent.change(screen.getByLabelText('Filter by status'), { target: { value: 'SCHEDULED' } })
  await waitFor(() => expect(get).toHaveBeenLastCalledWith('/search?type=events&sort=oldest&status=SCHEDULED&limit=20&offset=0'))

  fireEvent.click(screen.getByRole('tab', { name: 'Marketplace' }))
  await waitFor(() => expect(get).toHaveBeenLastCalledWith('/search?type=listings&sort=oldest&status=SCHEDULED&limit=20&offset=0'))

  fireEvent.change(screen.getByLabelText('Filter by category'), { target: { value: 'books' } })
  await waitFor(() => expect(get).toHaveBeenLastCalledWith('/search?type=listings&sort=oldest&category=books&status=SCHEDULED&limit=20&offset=0'))
})

it('paginates with Next and Previous buttons', async () => {
  const get = vi.spyOn(api, 'get').mockImplementation(async <T,>(path: string) => {
    const isPage2 = path.includes('offset=20')
    return {
      items: [
        {
          type: 'user',
          id: isPage2 ? 21 : 1,
          title: isPage2 ? 'user21' : 'user1',
          snippet: '',
          author_username: isPage2 ? 'user21' : 'user1',
          url: isPage2 ? '/profile/user21' : '/profile/user1',
          created_at: '2026-12-20T10:00:00Z',
          meta: {},
        },
      ],
      total: 25,
      limit: 20,
      offset: isPage2 ? 20 : 0,
      has_more: !isPage2,
    } as T
  })

  renderSearch()
  expect(await screen.findByRole('link', { name: 'user1' })).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Previous' })).toBeDisabled()

  fireEvent.click(screen.getByRole('button', { name: 'Next' }))
  expect(await screen.findByRole('link', { name: 'user21' })).toBeInTheDocument()
  expect(get).toHaveBeenLastCalledWith('/search?type=all&sort=recent&limit=20&offset=20')
  expect(screen.getByRole('button', { name: 'Next' })).toBeDisabled()

  fireEvent.click(screen.getByRole('button', { name: 'Previous' }))
  expect(await screen.findByRole('link', { name: 'user1' })).toBeInTheDocument()
})

it('shows an error message when the request fails', async () => {
  vi.spyOn(api, 'get').mockRejectedValue(new Error('Network down'))
  renderSearch()
  expect(await screen.findByRole('alert')).toHaveTextContent('Network down')
})
