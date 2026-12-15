import { Button } from '@/components/ui'
import { useMocks } from '@/lib/auth'

/**
 * "Continue with GitHub" — a full-page navigation to the OAuth start
 * endpoint. In mock mode there is no GitHub flow, so the host page is
 * notified via onUnavailable to show its own explanation.
 */
export default function GitHubButton({
  onUnavailable,
}: {
  onUnavailable?: () => void
}) {
  function handleClick() {
    if (useMocks) {
      onUnavailable?.()
      return
    }
    window.location.assign('/api/auth/oauth/github/start')
  }

  return (
    <Button variant="secondary" fullWidth onClick={handleClick}>
      Continue with GitHub
    </Button>
  )
}
