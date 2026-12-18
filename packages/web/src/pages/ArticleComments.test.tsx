import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { beforeEach, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import ArticlePage from './ArticlePage'
import { api } from '@/lib/api'
import { useAuthStore } from '@/stores/auth'

const article = {
  id: 7, slug: 'hello', title: 'Hello', author_username: 'alice', author_id: 1,
  author_avatar_url: null, summary: '', body_markdown: 'An article.', tags: [],
  cover_media_id: null, cover_url: null, is_draft: false, published_at: '2026-12-15T10:00:00Z',
  created_at: '2026-12-15T10:00:00Z', updated_at: '2026-12-15T10:00:00Z', comment_count: 63,
}

beforeEach(() => {
  vi.restoreAllMocks()
  useAuthStore.setState({ status: 'authenticated', user: {
    id: 2, username: 'bob', email: 'bob@example.com', role: 'USER', isActive: true, createdAt: new Date(),
  } })
})

function renderArticle() {
  return render(<MemoryRouter initialEntries={['/blog/hello']}>
    <Routes><Route path="/blog/:slug" element={<ArticlePage />} /></Routes>
  </MemoryRouter>)
}

it('opens a published article discussion with its server count', async () => {
  vi.spyOn(api, 'get').mockImplementation(async (path) => path === '/articles/hello' ? article : [])
  renderArticle()
  expect(await screen.findByRole('heading', { name: 'Discussion' })).toBeInTheDocument()
  expect(await screen.findByRole('button', { name: 'Hide comments (63)' })).toBeInTheDocument()
  expect(await screen.findByText('No comments yet.')).toBeInTheDocument()
})

it('does not fetch or expose a discussion on a draft', async () => {
  const get = vi.spyOn(api, 'get').mockResolvedValue({ ...article, is_draft: true, published_at: null })
  renderArticle()
  expect(await screen.findByText('Publish this article to enable comments.')).toBeInTheDocument()
  expect(screen.queryByLabelText('Write a comment')).not.toBeInTheDocument()
  expect(get).toHaveBeenCalledTimes(1)
})
