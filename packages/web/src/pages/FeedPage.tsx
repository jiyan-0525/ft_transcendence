import { useEffect, useState, type FormEvent } from 'react'
import { api, ApiError } from '@/lib/api'
import { useMocks } from '@/lib/auth'
import { useAuthStatus, useAuthStore } from '@/stores/auth'
import { PostComments } from '@/components/feed/PostComments'

import {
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
  image_url: string | null
  like_count: number
  liked_by_me: boolean
}

const PHOTO_MAX_BYTES = 5 * 1024 * 1024
const PHOTO_TYPES = ['image/jpeg', 'image/png', 'image/webp']

function publishPhoto(caption: string, file: File) {
  const form = new FormData()
  form.append('file', file)
  if (caption) form.append('body', caption)
  return api.post<Post>('/posts/photo', form)
}

export default function FeedPage() {
  const status = useAuthStatus()
  const currentUsername = useAuthStore((state) => state.user?.username)
  const canPost = status === 'authenticated' && !useMocks
  const [posts, setPosts] = useState<Post[]>([])
  const [body, setBody] = useState('')
  const [photo, setPhoto] = useState<File | null>(null)
  const [photoPreview, setPhotoPreview] = useState<string | null>(null)
  const [caption, setCaption] = useState('')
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
    if (!photo) {
      setPhotoPreview(null)
      return
    }
    const url = URL.createObjectURL(photo)
    setPhotoPreview(url)
    return () => URL.revokeObjectURL(url)
  }, [photo])

  function choosePhoto(file: File | undefined) {
    setSubmitError('')
    if (!file) return
    if (!PHOTO_TYPES.includes(file.type)) {
      setSubmitError('Use a JPEG, PNG or WebP image.')
      return
    }
    if (file.size > PHOTO_MAX_BYTES) {
      setSubmitError('The photo must be 5 MB or smaller.')
      return
    }
    setPhoto(file)
  }

  async function publish(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!canPost || loading || submitting || !body.trim()) return

    setSubmitting(true)
    setSubmitError('')
    try {
      const post = await api.post<Post>('/posts', { body: body.trim() })
      setPosts((current) => [post, ...current].slice(0, 30))
      setBody('')
    } catch (error) {
      setSubmitError(error instanceof ApiError ? error.message : 'Could not publish the post.')
    } finally {
      setSubmitting(false)
    }
  }

  async function publishPhotoPost(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!canPost || loading || submitting || !photo) return

    setSubmitting(true)
    setSubmitError('')
    try {
      const post = await publishPhoto(caption.trim(), photo)
      setPosts((current) => [post, ...current].slice(0, 30))
      setCaption('')
      setPhoto(null)
    } catch (error) {
      setSubmitError(error instanceof ApiError ? error.message : 'Could not publish the photo.')
    } finally {
      setSubmitting(false)
    }
  }

  async function toggleLike(post: Post) {
    setSubmitError('')
    try {
      const updated = post.liked_by_me
        ? await api.delete<Post>(`/posts/${post.id}/like`)
        : await api.put<Post>(`/posts/${post.id}/like`)
      setPosts((current) => current.map((item) => (item.id === post.id ? updated : item)))
    } catch (error) {
      setSubmitError(error instanceof ApiError ? error.message : 'Could not update the like.')
    }
  }

  async function deletePost(post: Post) {
    if (!window.confirm('Delete this post? This cannot be undone.')) return
    setSubmitError('')
    try {
      await api.delete(`/posts/${post.id}`)
      setPosts((current) => current.filter((item) => item.id !== post.id))
    } catch (error) {
      setSubmitError(error instanceof ApiError ? error.message : 'Could not delete the post.')
    }
  }

  function cancelPhoto() {
    setPhoto(null)
    setCaption('')
    setSubmitError('')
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
          {photo ? (
            <form onSubmit={publishPhotoPost}>
              <Card className="space-y-4 p-4 sm:p-5">
                <p className="font-semibold">Describe your photo</p>
                {photoPreview && (
                  <img
                    src={photoPreview}
                    alt="Selected photo preview"
                    className="max-h-80 w-full rounded-md object-contain bg-surface-muted"
                  />
                )}
                <label htmlFor="photo-caption" className="sr-only">
                  Photo caption
                </label>
                <textarea
                  id="photo-caption"
                  rows={3}
                  maxLength={2000}
                  value={caption}
                  disabled={!canPost || submitting}
                  onChange={(event) => setCaption(event.target.value)}
                  placeholder="Write a caption (optional)..."
                  className="w-full resize-none rounded-md border border-line bg-transparent p-3 text-ink placeholder:text-ink-muted focus:outline-none"
                />
                <div className="flex flex-wrap items-center justify-end gap-3 border-t border-line pt-3">
                  <Button type="button" variant="ghost" disabled={submitting} onClick={cancelPhoto}>
                    Cancel
                  </Button>
                  <Button type="submit" disabled={!canPost || loading || submitting}>
                    {submitting ? 'Uploading…' : 'Upload photo'}
                  </Button>
                </div>
              </Card>
            </form>
          ) : (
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

                <div className="mt-3 flex flex-wrap items-center justify-between gap-3 border-t border-line pt-3">
                  <div className="flex flex-wrap items-center gap-3 text-sm text-ink-muted">
                    <label className="cursor-pointer font-semibold text-brand-strong hover:underline">
                      Add a photo
                      <input
                        type="file"
                        accept={PHOTO_TYPES.join(',')}
                        disabled={!canPost || submitting}
                        onChange={(event) => choosePhoto(event.target.files?.[0])}
                        className="sr-only"
                      />
                    </label>
                    <span>
                      {useMocks ? 'Start the real API to publish posts.' :
                        status === 'guest' ? 'Log in to read and publish posts.' : ''}
                    </span>
                  </div>
                  <Button type="submit" disabled={!canPost || loading || submitting || !body.trim()}>
                    {submitting ? 'Publishing…' : 'Post'}
                  </Button>
                </div>
              </Card>
            </form>
          )}
          {submitError && <p role="alert">{submitError}</p>}
          {canPost && loading && <p role="status">Loading posts…</p>}
          {canPost && loadError && <p role="alert">{loadError}</p>}
          {canPost && posts.map((post) => (
            <Card key={post.id} className="p-4">
              <p className="font-semibold">{post.author_username}</p>
              <p className="whitespace-pre-wrap break-words">{post.body}</p>
              {post.image_url && (
                <img
                  src={post.image_url}
                  alt={`Photo by ${post.author_username}`}
                  className="mt-3 max-h-[32rem] w-full rounded-md object-contain"
                />
              )}
              <div className="mt-3 flex items-center gap-4 border-t border-line pt-3 text-sm">
                <button
                  type="button"
                  aria-pressed={post.liked_by_me}
                  aria-label={post.liked_by_me ? 'Unlike' : 'Like'}
                  onClick={() => void toggleLike(post)}
                  className={`flex items-center gap-1.5 hover:opacity-80 ${post.liked_by_me ? 'text-danger' : 'text-ink-muted'}`}
                >
                  <svg
                    aria-hidden="true"
                    viewBox="0 0 24 24"
                    className="h-5 w-5"
                    fill={post.liked_by_me ? 'currentColor' : 'none'}
                    stroke="currentColor"
                    strokeWidth={2}
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  >
                    <path d="M20.84 4.61a5.5 5.5 0 0 0-7.78 0L12 5.67l-1.06-1.06a5.5 5.5 0 0 0-7.78 7.78l1.06 1.06L12 21.23l7.78-7.78 1.06-1.06a5.5 5.5 0 0 0 0-7.78z" />
                  </svg>
                  <span>{post.like_count}</span>
                </button>
              </div>
              <PostComments postId={post.id} currentUsername={currentUsername} />
              {post.author_username === currentUsername && (
                <div className="mt-3 flex justify-end border-t border-line pt-3">
                  <Button variant="ghost" size="sm" onClick={() => void deletePost(post)}>
                    Delete
                  </Button>
                </div>
              )}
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
