import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { uploadImage } from '@/lib/media'
import { api } from '@/lib/api'
import { useMocks } from '@/lib/auth'
import { PostComments } from '@/components/feed/PostComments'
import { useAuthStatus, useAuthStore } from '@/stores/auth'

import {
  Avatar,
  Button,
  Card,
  CardContent,
  CardHeader,
  CardTitle,
  EmptyState,
} from '@/components/ui'

type Post = {
  id: number
  author_username: string
  body: string
  like_count?: number
  comment_count?: number
  liked_by_me?: boolean
  author_avatar_url?: string | null
  media?: { id: number; url: string; content_type: string }[]
}

export default function FeedPage() {
  const currentUsername = useAuthStore((state) => state.user?.username)
  const currentRole = useAuthStore((state) => state.user?.role)
  const [busyPost, setBusyPost] = useState<number | null>(null)
  const status = useAuthStatus()
  const canPost = status === 'authenticated' && !useMocks
  const [posts, setPosts] = useState<Post[]>([])
  const [body, setBody] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [preview, setPreview] = useState<string | null>(null)
  const [uploaded, setUploaded] = useState<{ file: File; id: number } | null>(null)
  const [uploadProgress, setUploadProgress] = useState<number | null>(null)
  const fileInput = useRef<HTMLInputElement>(null)
  const [loading, setLoading] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [loadError, setLoadError] = useState('')
  const [submitError, setSubmitError] = useState('')

  useEffect(() => {
    if (!canPost) return

    const controller = new AbortController()
    let active = true
    setLoading(true)
    setLoadError('')
    void api.get<Post[]>('/posts', { signal: controller.signal })
      .then((items) => {
        if (active) setPosts(items)
      })
      .catch(() => {
        if (active) setLoadError('Could not load posts. Refresh to try again.')
      })
      .finally(() => {
        if (active) setLoading(false)
      })

    return () => {
      active = false
      controller.abort()
    }
  }, [canPost])

  useEffect(() => {
    if (!file) { setPreview(null); return }
    if (typeof URL.createObjectURL !== 'function') { setPreview(null); return }
    const url = URL.createObjectURL(file)
    setPreview(url)
    return () => {
      if (typeof URL.revokeObjectURL === 'function') URL.revokeObjectURL(url)
    }
  }, [file])

  async function publish(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!canPost || loading || submitting || (!body.trim() && !file)) return

    setSubmitting(true)
    setSubmitError('')
    try {
      let mediaId = uploaded?.file === file ? uploaded.id : undefined
      if (file && !mediaId) {
        setUploadProgress(0)
        mediaId = (await uploadImage(file, setUploadProgress)).id
        setUploaded({ file, id: mediaId })
      }
      const post = await api.post<Post>('/posts', { body: body.trim(), media_ids: mediaId ? [mediaId] : [] })
      setPosts((current) => [post, ...current].slice(0, 30))
      setBody('')
      setFile(null)
      setUploaded(null)
      setUploadProgress(null)
      if (fileInput.current) fileInput.current.value = ''
    } catch (error) {
      setSubmitError(error instanceof Error ? error.message : 'Could not publish the post.')
    } finally {
      setSubmitting(false)
      setUploadProgress(null)
    }
  }

  async function deletePost(post: Post) {
    if (!window.confirm('Delete this post? This cannot be undone.')) return
    setSubmitError('')
    try {
      await api.delete(`/posts/${post.id}`)
      setPosts((current) => current.filter((item) => item.id !== post.id))
    } catch (error) {
      setSubmitError(error instanceof Error ? error.message : 'Could not delete the post.')
    }
  }

  async function toggleLike(post: Post) {
    if (busyPost !== null) return
    setBusyPost(post.id)
    setSubmitError('')
    try {
      const updated = post.liked_by_me
        ? await api.delete<Post>(`/posts/${post.id}/like`)
        : await api.put<Post>(`/posts/${post.id}/like`)
      setPosts((current) => current.map((item) => item.id === post.id ? updated : item))
    } catch (error) {
      setSubmitError(error instanceof Error ? error.message : 'Could not update like.')
    } finally { setBusyPost(null) }
  }

  return (
    <div className="flex flex-col gap-6">
      {/* Hero with decorative aurora waves */}
      <section className="relative overflow-hidden rounded-lg bg-aurora px-6 py-10 text-white shadow-soft sm:px-10 sm:py-14">
        <svg
          aria-hidden="true"
          viewBox="0 0 800 400"
          className="pointer-events-none absolute -right-24 -top-10 h-[150%] w-[70%] text-white/10"
          fill="none"
        >
          <path
            d="M0 300 C 150 200, 250 380, 400 260 S 650 120, 800 220 L 800 400 L 0 400 Z"
            fill="currentColor"
          />
          <path
            d="M0 340 C 180 260, 300 420, 460 300 S 700 200, 800 280 L 800 400 L 0 400 Z"
            fill="currentColor"
            opacity="0.6"
          />
        </svg>

        <div className="relative max-w-xl">
          <p className="text-sm font-medium uppercase tracking-wider text-white/80">
            Home feed
          </p>
          <h1 className="mt-2 font-display text-3xl font-bold tracking-tight sm:text-4xl">
            Your community, in one place.
          </h1>
          <p className="mt-3 max-w-lg text-white/90">
            Share a photo or a thought, catch up with friends and follow the
            communities you care about.
          </p>
        </div>
      </section>

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
        {/* Main column */}
        <div className="space-y-6">
          {/* Composer */}
          <form onSubmit={publish}>
            <Card className="p-4 sm:p-5">
              <div className="flex items-start gap-3">
                <span
                  aria-hidden="true"
                  className="grid h-10 w-10 shrink-0 place-items-center rounded-full bg-aurora text-sm font-semibold text-white"
                >
                  SN
                </span>
                <label htmlFor="composer" className="sr-only">
                  Write a post
                </label>
                <textarea
                  id="composer"
                  rows={2}
                  maxLength={2000}
                  value={body}
                  disabled={!canPost || submitting}
                  onChange={(event) => setBody(event.target.value)}
                  placeholder="Share something with your community..."
                  className="min-h-11 w-full resize-none bg-transparent pt-2 text-ink placeholder:text-ink-muted focus:outline-none"
                />
              </div>

              <div className="mt-3 space-y-2">
                <label htmlFor="post-image" className="block text-sm font-medium">Add an image (optional)</label>
                <input id="post-image" ref={fileInput} type="file" accept="image/jpeg,image/png,image/webp"
                  disabled={!canPost || submitting} onChange={(event) => { setFile(event.target.files?.[0] ?? null); setUploaded(null); setUploadProgress(null) }} />
                {file && (
                  <div className="space-y-2">
                    <div className="flex items-center gap-3">
                      <span className="text-sm">{file.name}</span>
                      <Button type="button" variant="secondary" size="sm" disabled={submitting} onClick={() => {
                        setFile(null); setUploaded(null); setUploadProgress(null); if (fileInput.current) fileInput.current.value = ''
                      }}>Remove image</Button>
                    </div>
                    {preview && <img src={preview} alt="Selected image preview" className="max-h-48 rounded-lg object-contain ring-1 ring-line" />}
                  </div>
                )}
                {uploadProgress !== null && (
                  <div className="space-y-1">
                    <div className="h-2 overflow-hidden rounded-full bg-surface-muted" role="progressbar" aria-label="Image upload progress" aria-valuenow={uploadProgress} aria-valuemin={0} aria-valuemax={100}>
                      <div className="h-full bg-brand transition-all" style={{ width: `${uploadProgress}%` }} />
                    </div>
                    <p className="text-sm text-ink-muted">Uploading… {uploadProgress}%</p>
                  </div>
                )}
              </div>
              <div className="mt-3 flex flex-wrap items-center justify-between gap-3 border-t border-line pt-3">
                <span className="text-sm text-ink-muted">
                  {useMocks ? 'Start the real API to publish posts.' :
                    status === 'guest' ? 'Log in to read and publish posts.' : ''}
                </span>
                <Button type="submit" disabled={!canPost || loading || submitting || (!body.trim() && !file)}>
                  {submitting ? 'Publishing…' : 'Post'}
                </Button>
              </div>
            </Card>

          </form>
          {submitError && <p role="alert">{submitError}</p>}
          {canPost && loading && <p role="status">Loading posts…</p>}
          {canPost && loadError && <p role="alert">{loadError}</p>}
          {canPost && posts.map((post) => (
            <Card key={post.id} className="p-4">
              <Link className="mb-3 flex items-center gap-3 font-semibold" to={`/profile/${encodeURIComponent(post.author_username)}`}>
                <Avatar name={post.author_username} src={post.author_avatar_url ?? undefined} size="sm" />{post.author_username}
              </Link>
              <p className="whitespace-pre-wrap break-words">{post.body}</p>
              {post.media?.map((media) => <img key={media.id} src={media.url} alt={`Image posted by ${post.author_username}`}
                loading="lazy" className="mt-3 max-h-[32rem] w-full rounded-lg object-contain" />)}
              <Button type="button" variant="secondary" size="sm" disabled={busyPost !== null}
                aria-pressed={post.liked_by_me ?? false} onClick={() => void toggleLike(post)}>
                {post.liked_by_me ? 'Unlike' : 'Like'} ({post.like_count ?? 0})
              </Button>
              {post.author_username === currentUsername && (
                <div className="mt-3 flex justify-end border-t border-line pt-3">
                  <Button variant="ghost" size="sm" onClick={() => void deletePost(post)}>
                    Delete
                  </Button>
                </div>
              )}
              <PostComments postId={post.id} currentUsername={currentUsername} currentRole={currentRole}
                commentCount={post.comment_count ?? 0}
                onCountChange={(count) => setPosts((current) => current.map((item) =>
                  item.id === post.id ? { ...item, comment_count: count } : item))} />
            </Card>
          ))}
          {(!canPost || (!loading && !loadError && posts.length === 0)) && (
            <EmptyState
              title="No posts yet"
              description={canPost ? 'Publish the first post.' : 'Log in to see the feed.'}
              icon={<span className="text-lg font-bold">#</span>}
            />
          )}
        </div>

        {/* Sidebar */}
        <aside className="space-y-6 lg:sticky lg:top-24 lg:self-start">
          <Card>
            <CardHeader>
              <CardTitle>Suggested for you</CardTitle>
            </CardHeader>
            <CardContent className="pt-2">
              <p className="text-sm text-ink-muted">
                Community suggestions appear here once the communities API
                lands.
              </p>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>What’s trending</CardTitle>
            </CardHeader>
            <CardContent className="pt-2">
              <p className="text-sm text-ink-muted">
                Trending topics appear here once search and content APIs land.
              </p>
            </CardContent>
          </Card>
        </aside>
      </div>
    </div>
  )
}
