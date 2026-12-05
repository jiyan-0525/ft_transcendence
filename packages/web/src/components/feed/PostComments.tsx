import { useEffect, useState, type FormEvent } from 'react'
import { api, ApiError } from '@/lib/api'
import { Button } from '@/components/ui'

export type Comment = {
  id: number
  post_id: number
  author_username: string
  body: string
  created_at: string
}

type PostCommentsProps = {
  postId: number
  currentUsername?: string
}

export function PostComments({ postId, currentUsername }: PostCommentsProps) {
  const [open, setOpen] = useState(false)
  const [comments, setComments] = useState<Comment[] | null>(null)
  const [draft, setDraft] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    if (!open || comments !== null) return

    let active = true
    setError('')
    api.get<Comment[]>(`/posts/${postId}/comments`)
      .then((items) => {
        if (active) setComments(items)
      })
      .catch(() => {
        if (active) setError('Could not load comments.')
      })

    return () => {
      active = false
    }
  }, [open, postId, comments])

  async function addComment(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const text = draft.trim()
    if (!text || busy) return

    setBusy(true)
    setError('')
    try {
      const created = await api.post<Comment>(`/posts/${postId}/comments`, { body: text })
      setComments((current) => [...(current ?? []), created])
      setDraft('')
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : 'Could not add the comment.')
    } finally {
      setBusy(false)
    }
  }

  async function deleteComment(comment: Comment) {
    if (!window.confirm('Delete this comment?')) return
    setError('')
    try {
      await api.delete(`/comments/${comment.id}`)
      setComments((current) => (current ?? []).filter((item) => item.id !== comment.id))
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : 'Could not delete the comment.')
    }
  }

  return (
    <div className="mt-3 border-t border-line pt-3">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen((value) => !value)}
        className="text-sm text-ink-muted hover:underline"
      >
        {open ? 'Hide comments' : 'Comments'}
      </button>

      {open && (
        <div className="mt-3 space-y-3">
          {comments === null && !error && (
            <p role="status" className="text-sm text-ink-muted">Loading comments…</p>
          )}
          {comments?.map((comment) => (
            <div key={comment.id} className="flex items-start justify-between gap-3 text-sm">
              <p className="min-w-0 break-words">
                <span className="font-semibold">{comment.author_username}</span>{' '}
                {comment.body}
              </p>
              {comment.author_username === currentUsername && (
                <button
                  type="button"
                  onClick={() => void deleteComment(comment)}
                  className="shrink-0 text-ink-muted hover:underline"
                >
                  Delete
                </button>
              )}
            </div>
          ))}
          {comments && comments.length === 0 && (
            <p className="text-sm text-ink-muted">No comments yet.</p>
          )}
          {error && <p role="alert" className="text-sm">{error}</p>}

          <form onSubmit={addComment} className="flex items-center gap-2">
            <label htmlFor={`comment-${postId}`} className="sr-only">
              Write a comment
            </label>
            <input
              id={`comment-${postId}`}
              maxLength={500}
              value={draft}
              disabled={busy || comments === null}
              onChange={(event) => setDraft(event.target.value)}
              placeholder="Write a comment..."
              className="min-w-0 flex-1 rounded-md border border-line bg-transparent px-3 py-2 text-sm text-ink placeholder:text-ink-muted focus:outline-none"
            />
            <Button type="submit" size="sm" disabled={busy || comments === null || !draft.trim()}>
              Comment
            </Button>
          </form>
        </div>
      )}
    </div>
  )
}
