import { useCallback, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import MarkdownPreview from '@/components/blog/MarkdownPreview'
import {
  Alert,
  Avatar,
  Badge,
  Button,
  Card,
  CardContent,
  CardHeader,
  CardTitle,
  EmptyState,
  Input,
  Spinner,
  Tabs,
  Textarea,
} from '@/components/ui'
import { api } from '@/lib/api'
import { uploadImage } from '@/lib/media'
import { useAuthStore } from '@/stores/auth'

export type Article = {
  id: number
  slug: string
  author_id: number
  author_username: string
  author_avatar_url: string | null
  title: string
  summary: string
  body_markdown: string
  tags: string[]
  cover_media_id: number | null
  cover_url: string | null
  is_draft: boolean
  published_at: string | null
  created_at: string
  updated_at: string
  comment_count?: number
}

export default function BlogPage() {
  const currentUsername = useAuthStore((state) => state.user?.username)
  const [scope, setScope] = useState<'published' | 'mine'>('published')
  const [articles, setArticles] = useState<Article[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const [editorOpen, setEditorOpen] = useState(false)
  const [editingId, setEditingId] = useState<number | null>(null)
  const [editingIsDraft, setEditingIsDraft] = useState(true)
  const [title, setTitle] = useState('')
  const [summary, setSummary] = useState('')
  const [tagsText, setTagsText] = useState('')
  const [bodyMarkdown, setBodyMarkdown] = useState('')
  const [coverFile, setCoverFile] = useState<File | null>(null)
  const [existingCoverId, setExistingCoverId] = useState<number | null>(null)
  const [coverRemoved, setCoverRemoved] = useState(false)
  const coverInput = useRef<HTMLInputElement>(null)
  const [saving, setSaving] = useState(false)
  const [formError, setFormError] = useState('')

  const loadArticles = useCallback(async (targetScope: 'published' | 'mine') => {
    setLoading(true)
    setError('')
    try {
      const items = await api.get<Article[]>(`/articles?scope=${targetScope}`)
      setArticles(items)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load articles.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void loadArticles(scope)
  }, [loadArticles, scope])

  function resetEditor() {
    setEditorOpen(false)
    setEditingId(null)
    setEditingIsDraft(true)
    setTitle('')
    setSummary('')
    setTagsText('')
    setBodyMarkdown('')
    setCoverFile(null)
    setExistingCoverId(null)
    setCoverRemoved(false)
    setFormError('')
    if (coverInput.current) coverInput.current.value = ''
  }

  function startNewArticle() {
    resetEditor()
    setEditorOpen(true)
  }

  function startEditArticle(article: Article) {
    setEditingId(article.id)
    setEditingIsDraft(article.is_draft)
    setTitle(article.title)
    setSummary(article.summary)
    setTagsText(article.tags.join(', '))
    setBodyMarkdown(article.body_markdown)
    setCoverFile(null)
    setExistingCoverId(article.cover_media_id)
    setCoverRemoved(false)
    setFormError('')
    setEditorOpen(true)
  }

  async function saveArticle(publishNow: boolean) {
    if (saving || !title.trim() || !bodyMarkdown.trim()) return
    setSaving(true)
    setFormError('')
    try {
      let coverMediaId: number | null | undefined = undefined
      if (coverFile) {
        coverMediaId = (await uploadImage(coverFile)).id
      } else if (coverRemoved) {
        coverMediaId = null
      } else if (editingId === null) {
        coverMediaId = null
      }

      const tags = tagsText
        .split(',')
        .map((t) => t.trim())
        .filter(Boolean)

      if (editingId !== null) {
        const payload: Record<string, unknown> = {
          title: title.trim(),
          summary: summary.trim(),
          body_markdown: bodyMarkdown.trim(),
          tags,
        }
        if (coverMediaId !== undefined) {
          payload.cover_media_id = coverMediaId
        }
        await api.patch<Article>(`/articles/${editingId}`, payload)
        if (editingIsDraft && publishNow) {
          await api.post<Article>(`/articles/${editingId}/publish`)
        }
      } else {
        await api.post<Article>('/articles', {
          title: title.trim(),
          summary: summary.trim(),
          body_markdown: bodyMarkdown.trim(),
          tags,
          cover_media_id: coverMediaId ?? null,
          publish: publishNow,
        })
      }

      const nextScope = publishNow ? 'published' : 'mine'
      resetEditor()
      if (scope !== nextScope) {
        setScope(nextScope)
      } else {
        await loadArticles(nextScope)
      }
    } catch (err) {
      setFormError(err instanceof Error ? err.message : 'Could not save article.')
    } finally {
      setSaving(false)
    }
  }

  async function publishDraft(article: Article) {
    setError('')
    try {
      await api.post<Article>(`/articles/${article.id}/publish`)
      await loadArticles(scope)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not publish article.')
    }
  }

  async function deleteArticle(article: Article) {
    if (!window.confirm('Delete this article? This cannot be undone.')) return
    setError('')
    try {
      await api.delete(`/articles/${article.id}`)
      setArticles((current) => current.filter((item) => item.id !== article.id))
      if (editingId === article.id) resetEditor()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not delete article.')
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="font-display text-3xl font-bold text-ink">Blog</h1>
          <p className="mt-1 text-sm text-ink-muted">
            Write Markdown articles, preview drafts and publish to the community.
          </p>
        </div>
        {!editorOpen && (
          <Button onClick={startNewArticle}>New article</Button>
        )}
      </div>

      {editorOpen && (
        <Card>
          <CardHeader>
            <CardTitle>{editingId !== null ? 'Edit article' : 'Write an article'}</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            {formError && <Alert tone="danger">{formError}</Alert>}

            <Input
              id="article-title"
              label="Title"
              required
              maxLength={200}
              value={title}
              disabled={saving}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="Give your article a clear title"
            />

            <Input
              id="article-summary"
              label="Summary"
              maxLength={500}
              value={summary}
              disabled={saving}
              onChange={(e) => setSummary(e.target.value)}
              placeholder="Optional short description"
            />

            <Input
              id="article-tags"
              label="Tags (comma-separated)"
              value={tagsText}
              disabled={saving}
              onChange={(e) => setTagsText(e.target.value)}
              placeholder="e.g. engineering, react, release"
            />

            <div className="space-y-2">
              <label htmlFor="article-cover" className="block text-sm font-medium text-ink">
                Cover image (optional)
              </label>
              <input
                id="article-cover"
                ref={coverInput}
                type="file"
                accept="image/jpeg,image/png,image/webp"
                disabled={saving}
                onChange={(e) => {
                  setCoverFile(e.target.files?.[0] ?? null)
                  setCoverRemoved(false)
                }}
              />
              {(coverFile || (existingCoverId !== null && !coverRemoved)) && (
                <div className="flex items-center gap-3">
                  <span className="text-sm text-ink-muted">
                    {coverFile ? coverFile.name : 'Current cover image attached'}
                  </span>
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    disabled={saving}
                    onClick={() => {
                      setCoverFile(null)
                      setCoverRemoved(true)
                      if (coverInput.current) coverInput.current.value = ''
                    }}
                  >
                    Remove cover
                  </Button>
                </div>
              )}
            </div>

            <div className="grid gap-4 md:grid-cols-2">
              <Textarea
                id="article-body"
                label="Markdown content"
                required
                rows={10}
                maxLength={20000}
                value={bodyMarkdown}
                disabled={saving}
                onChange={(e) => setBodyMarkdown(e.target.value)}
                placeholder="Write using Markdown (# Heading, **bold**, `code`, - list)..."
              />
              <div className="space-y-1.5">
                <p className="text-sm font-medium text-ink">Live preview</p>
                <div className="min-h-[15.5rem] rounded-lg border border-line bg-surface p-4">
                  <MarkdownPreview source={bodyMarkdown} />
                </div>
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-end gap-3 border-t border-line pt-4">
              <Button type="button" variant="ghost" disabled={saving} onClick={resetEditor}>
                Cancel
              </Button>
              {editingId !== null && !editingIsDraft ? (
                <Button
                  type="button"
                  disabled={saving || !title.trim() || !bodyMarkdown.trim()}
                  onClick={() => void saveArticle(true)}
                >
                  {saving ? 'Saving…' : 'Save changes'}
                </Button>
              ) : (
                <>
                  <Button
                    type="button"
                    variant="secondary"
                    disabled={saving || !title.trim() || !bodyMarkdown.trim()}
                    onClick={() => void saveArticle(false)}
                  >
                    {saving ? 'Saving…' : 'Save draft'}
                  </Button>
                  <Button
                    type="button"
                    disabled={saving || !title.trim() || !bodyMarkdown.trim()}
                    onClick={() => void saveArticle(true)}
                  >
                    {saving ? 'Publishing…' : 'Publish'}
                  </Button>
                </>
              )}
            </div>
          </CardContent>
        </Card>
      )}

      <Tabs
        label="Article filter"
        value={scope}
        onChange={(val) => setScope(val as 'published' | 'mine')}
        items={[
          { value: 'published', label: 'Published' },
          { value: 'mine', label: 'My articles & drafts' },
        ]}
      />

      {error && <Alert tone="danger">{error}</Alert>}

      {loading ? (
        <div className="flex items-center gap-2 text-sm text-ink-muted">
          <Spinner size="sm" /> Loading articles…
        </div>
      ) : articles.length === 0 ? (
        <EmptyState
          title={scope === 'mine' ? 'No drafts or articles yet' : 'No published articles yet'}
          description="Write your first Markdown article to share with the community."
        />
      ) : (
        <div className="space-y-4">
          {articles.map((article) => (
            <Card key={article.id} className="p-5">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <Link
                      to={`/blog/${encodeURIComponent(article.slug)}`}
                      className="font-display text-xl font-bold text-ink hover:text-brand"
                    >
                      {article.title}
                    </Link>
                    {article.is_draft && <Badge tone="warning">Draft</Badge>}
                  </div>
                  <div className="flex items-center gap-2 text-sm text-ink-muted">
                    <Avatar
                      name={article.author_username}
                      src={article.author_avatar_url ?? undefined}
                      size="sm"
                    />
                    <span>{article.author_username}</span>
                  </div>
                </div>
                {article.author_username === currentUsername && (
                  <div className="flex flex-wrap items-center gap-2">
                    {article.is_draft && (
                      <Button
                        size="sm"
                        onClick={() => void publishDraft(article)}
                      >
                        Publish
                      </Button>
                    )}
                    <Button
                      variant="secondary"
                      size="sm"
                      onClick={() => startEditArticle(article)}
                    >
                      Edit
                    </Button>
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => void deleteArticle(article)}
                    >
                      Delete
                    </Button>
                  </div>
                )}
              </div>

              {article.summary && (
                <p className="mt-3 text-sm text-ink-muted">{article.summary}</p>
              )}

              {article.cover_url && (
                <img
                  src={article.cover_url}
                  alt={`Cover for ${article.title}`}
                  loading="lazy"
                  className="mt-3 max-h-64 w-full rounded-lg object-cover"
                />
              )}

              <div className="mt-4 border-t border-line pt-4">
                <MarkdownPreview source={article.body_markdown} />
              </div>

              {article.tags.length > 0 && (
                <div className="mt-3 flex flex-wrap gap-2">
                  {article.tags.map((tag) => (
                    <Badge key={tag} tone="neutral">
                      #{tag}
                    </Badge>
                  ))}
                </div>
              )}
              {!article.is_draft && <Link
                to={`/blog/${encodeURIComponent(article.slug)}#comments`}
                className="mt-3 inline-block text-sm text-ink-muted hover:underline">
                Comments ({article.comment_count ?? 0})
              </Link>}
            </Card>
          ))}
        </div>
      )}
    </div>
  )
}
