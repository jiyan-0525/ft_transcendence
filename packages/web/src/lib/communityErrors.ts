import { ApiError } from '@/lib/api'

/**
 * User-facing text for a failed community request.
 * The server's 4xx messages are already written for users (contract §8),
 * so show them; keep the fallback for network and server errors.
 */
export function communityErrorMessage(error: unknown, fallback: string): string {
  if (!(error instanceof ApiError)) return fallback
  if (error.status === 401) return 'Your session has expired. Please log in again.'
  if (error.status >= 500 || !error.message) return fallback
  return error.message
}
