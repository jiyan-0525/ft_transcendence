import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { api } from '@/lib/api'
import { listCommunityPosts } from '@/lib/communities'
import { communityErrorMessage } from '@/lib/communityErrors'
import { uploadImage } from '@/lib/media'
import type { Community, CommunityPost } from '@/types/communities'
import { PostComments } from '@/components/feed/PostComments'
import { Avatar, Button, Card, CardContent, CardHeader, CardTitle, EmptyState } from '@/components/ui'

const PAGE_SIZE = 20

type Props = {
  community: Community
  currentUsername?: string
  currentRole?: string
}

/**
 * Members-only post list and composer for one community (contract §6).
 * Reads use GET /communities/{slug}/posts; writes reuse /posts with community_id.
 */
export function CommunityPosts({ community, currentUsername, currentRole }: Props) {
  const isMember = community.viewer_role !== null
  const isOwner = community.viewer_role === 'OWNER'
  const isStaff = currentRole === 'ADMIN' || currentRole === 'MODERATOR'

  const [posts, setPosts] = useState<CommunityPost[]>([])
  const [page, setPage] = useState(1)
  const [hasMore, setHasMore] = useState(false)
  const [loading, setLoading] = useState(false)
  const [loadError, setLoadError] = useState('')
  const [actionError, setActionError] = useState('')
  const [busyPost, setBusyPost] = useState<number | null>(null)

  const [body, setBody] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [uploaded, setUploaded] = useState<{ file: File; id: number } | null>(null)
  const [uploadProgress, setUploadProgress] = useState<number | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const fileInput = useRef<HTMLInputElement>(null)

  useEffect(() => {
    if (!isMember) return
    let active = true
    setLoading(true)
    setLoadError('')
    listCommunityPosts(community.slug, { page, limit: PAGE_SIZE })
      .then((result) => {
        if (!active) return
        setPosts((current) => {
          if (page === 1) return result.items
          const seen = new Set(current.map((post) => post.id))
          return [...current, ...result.items.filter((post) => !seen.has(post.id))]
        })
        setHasMore(result.has_more)
      })
      .catch((error: unknown) => {
        if (active) setLoadError(communityErrorMessage(error, 'Could not load posts.'))
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [community.slug, isMember, page])

  async function publish(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (submitting || (!body.trim() && !file)) return
    setSubmitting(true)
    setActionError('')
    try {
      let mediaId = uploaded?.file === file ? uploaded.id : undefined
      if (file && !mediaId) {
        setUploadProgress(0)
        mediaId = (await uploadImage(file, setUploadProgress)).id
        setUploaded({ file, id: mediaId })
      }
      const post = await api.post<CommunityPost>('/posts', {
        body: body.trim(),
        media_ids: mediaId ? [mediaId] : [],
        community_id: community.id,
      })
      setPosts((current) => [post, ...current])
      setBody('')
      setFile(null)
      setUploaded(null)
      if (fileInput.current) fileInput.current.value = ''
    } catch (error) {
      setActionError(communityErrorMessage(error, 'Could not publish the post.'))
    } finally {
      setSubmitting(false)
      setUploadProgress(null)
    }
  }

  async function toggleLike(post: CommunityPost) {
    if (busyPost !== null) return
    setBusyPost(post.id)
    setActionError('')
    try {
      const updated = post.liked_by_me
        ? await api.delete<CommunityPost>(`/posts/${post.id}/like`)
        : await api.put<CommunityPost>(`/posts/${post.id}/like`)
      setPosts((current) => current.map((item) => (item.id === post.id ? updated : item)))
    } catch (error) {
      setActionError(communityErrorMessage(error, 'Could not update the like.'))
    } finally {
      setBusyPost(null)
    }
  }

  async function deletePost(post: CommunityPost) {
    if (!window.confirm('Delete this post? This cannot be undone.')) return
    setActionError('')
    try {
      await api.delete(`/posts/${post.id}`)
      setPosts((current) => current.filter((item) => item.id !== post.id))
    } catch (error) {
      setActionError(communityErrorMessage(error, 'Could not delete the post.'))
    }
  }

  if (!isMember) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Posts</CardTitle>
        </CardHeader>
        <CardContent>
          <EmptyState title="Join to see posts" description="Posts in this community are visible to members only." />
        </CardContent>
      </Card>
    )
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Posts</CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        <form onSubmit={publish} className="space-y-3 rounded-lg border border-line p-3">
          <label htmlFor="community-composer" className="sr-only">
            Write a post in {community.name}
          </label>
          <textarea
            id="community-composer"
            rows={2}
            maxLength={2000}
            value={body}
            disabled={submitting}
            onChange={(event) => setBody(event.target.value)}
            placeholder={`Share something with ${community.name}...`}
            className="min-h-11 w-full resize-none bg-transparent text-ink placeholder:text-ink-muted focus:outline-none"
          />
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <label htmlFor="community-post-image" className="text-sm font-medium">
                Image (optional)
              </label>
              <input
                id="community-post-image"
                ref={fileInput}
                type="file"
                accept="image/jpeg,image/png,image/webp"
                disabled={submitting}
                onChange={(event) => {
                  setFile(event.target.files?.[0] ?? null)
                  setUploaded(null)
                }}
              />
            </div>
            <Button type="submit" disabled={submitting || (!body.trim() && !file)}>
              {submitting ? 'Publishing…' : 'Post'}
            </Button>
          </div>
          {uploadProgress !== null && (
            <p role="status" className="text-sm text-ink-muted">
              Uploading… {uploadProgress}%
            </p>
          )}
        </form>

        {actionError && (
          <p role="alert" className="text-sm text-danger">
            {actionError}
          </p>
        )}
        {loadError && (
          <p role="alert" className="text-sm text-danger">
            {loadError}
          </p>
        )}

        {posts.map((post) => {
          const canDelete = post.author_username === currentUsername || isOwner || isStaff
          return (
            <article key={post.id} className="rounded-lg border border-line p-4">
              <Link
                className="mb-3 flex items-center gap-3 font-semibold"
                to={`/profile/${encodeURIComponent(post.author_username)}`}
              >
                <Avatar name={post.author_username} src={post.author_avatar_url ?? undefined} size="sm" />
                {post.author_username}
              </Link>
              <p className="whitespace-pre-wrap break-words">{post.body}</p>
              {post.media?.map((media) => (
                <img
                  key={media.id}
                  src={media.url}
                  alt={`Image posted by ${post.author_username}`}
                  loading="lazy"
                  className="mt-3 max-h-[32rem] w-full rounded-lg object-contain"
                />
              ))}
              <div className="mt-3 flex items-center justify-between gap-2">
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  disabled={busyPost !== null}
                  aria-pressed={post.liked_by_me ?? false}
                  onClick={() => void toggleLike(post)}
                >
                  {post.liked_by_me ? 'Unlike' : 'Like'} ({post.like_count ?? 0})
                </Button>
                {canDelete && (
                  <Button type="button" variant="ghost" size="sm" onClick={() => void deletePost(post)}>
                    Delete
                  </Button>
                )}
              </div>
              <PostComments
                postId={post.id}
                currentUsername={currentUsername}
                currentRole={currentRole}
                canModerate={isOwner}
                commentCount={post.comment_count ?? 0}
                onCountChange={(count) =>
                  setPosts((current) =>
                    current.map((item) => (item.id === post.id ? { ...item, comment_count: count } : item)),
                  )
                }
              />
            </article>
          )
        })}

        {loading && (
          <p role="status" className="text-sm text-ink-muted">
            Loading posts…
          </p>
        )}
        {!loading && !loadError && posts.length === 0 && (
          <EmptyState title="No posts yet" description="Be the first to post in this community." />
        )}
        {hasMore && !loading && (
          <Button type="button" variant="secondary" onClick={() => setPage((current) => current + 1)}>
            Load more posts
          </Button>
        )}
      </CardContent>
    </Card>
  )
}
