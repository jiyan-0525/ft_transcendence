import { useEffect, useState, type FormEvent } from 'react'
import { api, ApiError } from '@/lib/api'
import { Button } from '@/components/ui'

export type Comment = {
  id: number
  post_id: number | null
  article_id: number | null
  author_id: number
  author_username: string
  body: string
  created_at: string
}

type Props = {
  resource: 'posts' | 'articles'
  targetId: number
  initialCount: number
  currentUsername?: string
  currentRole?: string
  initiallyOpen?: boolean
  onCountChange?: (count: number) => void
  /** Extra delete rights, e.g. the owner of the post's community. */
  canModerate?: boolean
}

const PAGE_SIZE = 50

/** Parent supplies the server total; a loaded page is never used as the total. */
export function CommentThread({
  resource, targetId, initialCount, currentUsername, currentRole,
  initiallyOpen = false, onCountChange, canModerate: canModerateProp = false,
}: Props) {
  const [open, setOpen] = useState(initiallyOpen)
  const [count, setCount] = useState(initialCount)
  const [comments, setComments] = useState<Comment[] | null>(null)
  const [nextAfter, setNextAfter] = useState<number | null>(null)
  const [hasMore, setHasMore] = useState(false)
  const [draft, setDraft] = useState('')
  const [loading, setLoading] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [retry, setRetry] = useState(0)
  const endpoint = `/${resource}/${targetId}/comments`

  useEffect(() => { setCount(initialCount) }, [initialCount])

  useEffect(() => {
    if (!open || comments !== null) return
    let active = true
    setLoading(true)
    setError('')
    void api.get<Comment[]>(endpoint)
      .then((items) => {
        if (!active) return
        setComments(items)
        setNextAfter(items.at(-1)?.id ?? null)
        setHasMore(items.length === PAGE_SIZE)
      })
      .catch((caught: unknown) => {
        if (active) setError(caught instanceof ApiError ? caught.message : 'Could not load comments.')
      })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [open, comments, endpoint, retry])

  async function loadMore() {
    if (loading || busy || nextAfter === null) return
    setLoading(true)
    setError('')
    try {
      const items = await api.get<Comment[]>(`${endpoint}?after=${nextAfter}`)
      setComments((current) => {
        const byId = new Map((current ?? []).map((item) => [item.id, item]))
        items.forEach((item) => byId.set(item.id, item))
        return [...byId.values()].sort((a, b) => a.id - b.id)
      })
      if (items.length) setNextAfter(items.at(-1)!.id)
      setHasMore(items.length === PAGE_SIZE)
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : 'Could not load more comments.')
    } finally { setLoading(false) }
  }

  function updateCount(value: number) {
    setCount(value)
    onCountChange?.(value)
  }

  async function addComment(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!draft.trim() || busy || loading || comments === null) return
    setBusy(true)
    setError('')
    try {
      const created = await api.post<Comment>(endpoint, { body: draft.trim() })
      setComments((current) => [...(current ?? []), created])
      // Do not advance the paging cursor: older unloaded comments may sit
      // between the last fetched page and this newly created comment.
      updateCount(count + 1)
      setDraft('')
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : 'Could not add the comment.')
    } finally { setBusy(false) }
  }

  async function deleteComment(comment: Comment) {
    if (busy || loading || !window.confirm('Delete this comment?')) return
    setBusy(true)
    setError('')
    try {
      await api.delete(`/comments/${comment.id}`)
      setComments((current) => (current ?? []).filter((item) => item.id !== comment.id))
      updateCount(Math.max(0, count - 1))
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : 'Could not delete the comment.')
    } finally { setBusy(false) }
  }

  const canModerate = canModerateProp || currentRole === 'ADMIN' || currentRole === 'MODERATOR'
  return <section className="mt-3 border-t border-line pt-3" aria-label="Comments">
    <button type="button" aria-expanded={open} onClick={() => setOpen((value) => !value)}
      className="text-sm text-ink-muted hover:underline">
      {open ? 'Hide comments' : 'Comments'} ({count})
    </button>
    {open && <div className="mt-3 space-y-3">
      {loading && <p role="status" className="text-sm text-ink-muted">Loading comments…</p>}
      {comments?.map((comment) => <div key={comment.id} className="flex items-start justify-between gap-3 text-sm">
        <p className="min-w-0 whitespace-pre-wrap break-words">
          <span className="font-semibold">{comment.author_username}</span>{' '}{comment.body}
        </p>
        {(comment.author_username === currentUsername || canModerate) &&
          <button type="button" disabled={busy || loading} onClick={() => void deleteComment(comment)}
            className="shrink-0 text-ink-muted hover:underline disabled:opacity-50">Delete</button>}
      </div>)}
      {comments?.length === 0 && <p className="text-sm text-ink-muted">No comments yet.</p>}
      {error && <p role="alert" className="text-sm">{error}</p>}
      {error && comments === null && <Button size="sm" variant="secondary" disabled={loading}
        onClick={() => setRetry((value) => value + 1)}>Retry comments</Button>}
      {hasMore && <Button size="sm" variant="secondary" disabled={busy || loading}
        onClick={() => void loadMore()}>Load more comments</Button>}
      <form onSubmit={addComment} className="flex items-center gap-2">
        <label htmlFor={`comment-${resource}-${targetId}`} className="sr-only">Write a comment</label>
        <input id={`comment-${resource}-${targetId}`} maxLength={500} value={draft}
          disabled={busy || loading || comments === null} onChange={(event) => setDraft(event.target.value)}
          placeholder="Write a comment..."
          className="min-w-0 flex-1 rounded-md border border-line bg-transparent px-3 py-2 text-sm text-ink placeholder:text-ink-muted focus:outline-none" />
        <Button type="submit" size="sm" disabled={busy || loading || comments === null || !draft.trim()}>Comment</Button>
      </form>
    </div>}
  </section>
}
