import { CommentThread } from './CommentThread'

type PostCommentsProps = {
  postId: number
  currentUsername?: string
  currentRole?: string
  commentCount?: number
  onCountChange?: (count: number) => void
  canModerate?: boolean
}

export function PostComments({
  postId, currentUsername, currentRole, commentCount = 0, onCountChange, canModerate,
}: PostCommentsProps) {
  return <CommentThread key={postId} resource="posts" targetId={postId}
    initialCount={commentCount} currentUsername={currentUsername} currentRole={currentRole}
    onCountChange={onCountChange} canModerate={canModerate} />
}
