import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import MarkdownPreview from '@/components/blog/MarkdownPreview'
import { CommentThread } from '@/components/feed/CommentThread'
import type { Article } from '@/pages/BlogPage'
import {
  Alert,
  Avatar,
  Badge,
  Button,
  Card,
  CardContent,
  Spinner,
} from '@/components/ui'
import { api } from '@/lib/api'
import { useAuthStore } from '@/stores/auth'

export default function ArticlePage() {
  const { slug } = useParams<{ slug: string }>()
  const navigate = useNavigate()
  const currentUsername = useAuthStore((state) => state.user?.username)
  const currentRole = useAuthStore((state) => state.user?.role)
  const [article, setArticle] = useState<Article | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    if (!slug) return
    let active = true
    setLoading(true)
    setError('')
    void api
      .get<Article>(`/articles/${encodeURIComponent(slug)}`)
      .then((data) => {
        if (active) setArticle(data)
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof Error ? err.message : 'Article not found.')
        }
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [slug])

  async function publishNow() {
    if (!article) return
    setError('')
    try {
      setArticle(await api.post<Article>(`/articles/${article.id}/publish`))
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not publish article.')
    }
  }

  async function deleteNow() {
    if (!article || !window.confirm('Delete this article? This cannot be undone.')) return
    setError('')
    try {
      await api.delete(`/articles/${article.id}`)
      navigate('/blog')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not delete article.')
    }
  }

  if (loading) {
    return (
      <div className="flex items-center gap-2 text-sm text-ink-muted">
        <Spinner size="sm" /> Loading article…
      </div>
    )
  }

  if (error || !article) {
    return (
      <div className="space-y-4">
        <Alert tone="danger">{error || 'Article not found.'}</Alert>
        <Link to="/blog" className="text-sm font-medium text-brand underline">
          Back to Blog
        </Link>
      </div>
    )
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Link to="/blog" className="text-sm font-medium text-brand hover:underline">
          ← Back to Blog
        </Link>
        {article.author_username === currentUsername && (
          <div className="flex items-center gap-2">
            {article.is_draft && (
              <Button size="sm" onClick={() => void publishNow()}>
                Publish
              </Button>
            )}
            <Button variant="ghost" size="sm" onClick={() => void deleteNow()}>
              Delete
            </Button>
          </div>
        )}
      </div>

      <Card>
        <CardContent className="space-y-4 pt-6">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="font-display text-3xl font-bold text-ink">{article.title}</h1>
            {article.is_draft && <Badge tone="warning">Draft</Badge>}
          </div>

          <div className="flex items-center gap-3 text-sm text-ink-muted">
            <Avatar
              name={article.author_username}
              src={article.author_avatar_url ?? undefined}
              size="sm"
            />
            <span>{article.author_username}</span>
            {article.published_at && (
              <span>· {new Date(article.published_at).toLocaleDateString()}</span>
            )}
          </div>

          {article.summary && (
            <p className="text-base text-ink-muted">{article.summary}</p>
          )}

          {article.cover_url && (
            <img
              src={article.cover_url}
              alt={`Cover for ${article.title}`}
              className="max-h-96 w-full rounded-lg object-cover"
            />
          )}

          <div className="border-t border-line pt-4">
            <MarkdownPreview source={article.body_markdown} />
          </div>

          {article.tags.length > 0 && (
            <div className="flex flex-wrap gap-2 border-t border-line pt-4">
              {article.tags.map((tag) => (
                <Badge key={tag} tone="neutral">
                  #{tag}
                </Badge>
              ))}
            </div>
          )}
        </CardContent>
      </Card>
      {article.is_draft ? (
        <p className="text-sm text-ink-muted">Publish this article to enable comments.</p>
      ) : <Card id="comments" className="p-5">
        <h2 className="text-xl font-semibold">Discussion</h2>
        <CommentThread key={article.id} resource="articles" targetId={article.id}
          initiallyOpen initialCount={article.comment_count ?? 0}
          currentUsername={currentUsername} currentRole={currentRole}
          onCountChange={(count) => setArticle((current) => current ? { ...current, comment_count: count } : current)} />
      </Card>}
    </div>
  )
}
