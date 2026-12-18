import { useState } from 'react'
import { Card } from '@/components/ui'
import NotificationInbox from '@/components/notifications/NotificationInbox'

export default function NotificationsPage() {
  const [unread, setUnread] = useState(0)
  return <Card className="overflow-hidden">
    <h1 className="border-b border-line p-5 text-2xl font-bold">Notifications ({unread} unread)</h1>
    <NotificationInbox onUnreadCountChange={setUnread} />
  </Card>
}
