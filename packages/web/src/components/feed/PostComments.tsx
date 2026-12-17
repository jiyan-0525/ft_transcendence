import { CommentThread } from './CommentThread'

type PostCommentsProps = {
  postId: number
  currentUsername?: string
  currentRole?: string
  commentCount?: number
  onCountChange?: (count: number) => void
}

export function PostComments({
  postId, currentUsername, currentRole, commentCount = 0, onCountChange,
}: PostCommentsProps) {
  return <CommentThread key={postId} resource="posts" targetId={postId}
    initialCount={commentCount} currentUsername={currentUsername} currentRole={currentRole}
    onCountChange={onCountChange} />
}
