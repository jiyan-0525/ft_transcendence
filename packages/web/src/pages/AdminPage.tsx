import { useState } from 'react'
import { useAuthStore } from '@/stores/auth'
import { Alert, Button } from '@/components/ui'
import AdminUsersPanel from './AdminUsersPanel'
import AdminContentPanel from './AdminContentPanel'

export default function AdminPage() {
  const role = useAuthStore((s) => s.user?.role)
  const [tab, setTab] = useState<'users' | 'content'>('users')
  if (role !== 'ADMIN' && role !== 'MODERATOR') return <Alert tone="danger">Access denied</Alert>
  return <div className="space-y-4">
    {role === 'ADMIN' && <nav aria-label="Administration sections" className="flex gap-3">
      <Button variant={tab === 'users' ? 'primary' : 'secondary'} onClick={() => setTab('users')}>Users</Button>
      <Button variant={tab === 'content' ? 'primary' : 'secondary'} onClick={() => setTab('content')}>Content</Button>
    </nav>}
    {role === 'ADMIN' && tab === 'users' ? <AdminUsersPanel /> : <AdminContentPanel />}
  </div>
}
