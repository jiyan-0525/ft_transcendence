import type { ReactNode } from 'react'
import { Navigate, useLocation } from 'react-router-dom'
import { Alert } from '@/components/ui'
import { selectIsStaff, useAuthStatus, useAuthStore } from '@/stores/auth'
import SessionChecking from './SessionChecking'

type GuardProps = {
  children: ReactNode
}

/** UI entry for staff; each API separately enforces user or content permissions. */
export default function RequireStaff({ children }: GuardProps) {
  const status = useAuthStatus()
  const isAdmin = useAuthStore(selectIsStaff)
  const location = useLocation()

  if (status === 'unknown') return <SessionChecking />

  if (status === 'guest') {
    return <Navigate to="/login" replace state={{ from: location }} />
  }

  if (!isAdmin) {
    return (
      <Alert tone="danger" title="Access denied" className="max-w-xl">
        Only platform administrators and moderators can open this page.
      </Alert>
    )
  }

  return <>{children}</>
}
