import { Link } from 'react-router-dom'
import { useStartChat } from '@/lib/chat'
import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { api, ApiError } from '@/lib/api'
import {
  Alert,
  Button,
  Card,
  CardContent,
  CardHeader,
  CardTitle,
  EmptyState,
} from '@/components/ui'

type FriendRequestStatus = 'PENDING' | 'ACCEPTED' | 'REJECTED'

type FriendRequest = {
  id: number
  requester_id: number
  requester_username: string
  addressee_id: number
  addressee_username: string
  addressee_public_id?: string
  status: FriendRequestStatus
  created_at: string
}

type FriendRequestList = {
  incoming: FriendRequest[]
  outgoing: FriendRequest[]
}

type Friend = {
  user_id: number
  username: string
  public_id?: string
  since: string
}

export default function FriendsPage() {
  const chat = useStartChat()
  const [friendRequests, setFriendRequests] = useState<FriendRequestList>({
    incoming: [],
    outgoing: [],
  })
  const [friends, setFriends] = useState<Friend[]>([])
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [identifierInput, setIdentifierInput] = useState('')
  const [loadError, setLoadError] = useState('')
  const [success, setSuccess] = useState('')

  const loadData = useCallback(async (signal?: AbortSignal) => {
    setLoading(true)
    setLoadError('')
    try {
      const [requests, friends] = await Promise.all([
        api.get<FriendRequestList>('/friends/requests', { signal }),
        api.get<Friend[]>('/friends', { signal }),
      ])
      setFriendRequests(requests)
      setFriends(friends)
    } catch (error) {
      if (!signal?.aborted && error instanceof Error) {
        setLoadError('Could not load friends. Refresh to try again.')
      }
    } finally {
      if (!signal?.aborted) setLoading(false)
    }
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    void loadData(controller.signal)
    return () => controller.abort()
  }, [loadData])

  async function runAction(action: () => Promise<unknown>, message = '') {
    setBusy(true)
    setSuccess('')
    setLoadError('')
    try {
      await action()
      setIdentifierInput('')
      await loadData()
      setSuccess(message)
    } catch (error) {
      setLoadError(error instanceof Error ? error.message : 'Could not complete the action.')
    } finally {
      setBusy(false)
    }
  }

  function sendRequest(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy) return
    const identifier = identifierInput.trim().replace(/^@/, '')
    if (!identifier) {
      setLoadError('Enter a username or the User ID from their profile.')
      return
    }
    void runAction(async () => {
      let targetId: number
      if (/^SN-/i.test(identifier)) {
        await api.post('/friends/requests', { public_id: identifier.toUpperCase() })
        return
      }
      if (/^\d+$/.test(identifier)) {
        targetId = Number(identifier)
        if (!Number.isSafeInteger(targetId) || targetId <= 0) throw new Error('Enter a positive User ID.')
      } else {
        try {
          const profile = await api.get<{ id: number }>(`/users/by-username/${encodeURIComponent(identifier)}`)
          targetId = profile.id
        } catch (error) {
          if (error instanceof ApiError && error.status === 404) {
            throw new Error('User not found. Check the exact username or paste their public User ID.')
          }
          throw error
        }
      }
      await api.post('/friends/requests', { user_id: targetId })
    }, 'Friend request sent.')
  }

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader>
          <CardTitle>Add a friend</CardTitle>
        </CardHeader>
        <CardContent>
          {chat.error && <Alert tone="danger">{chat.error}</Alert>}
          {loadError ? <Alert tone="danger">{loadError}</Alert> : null}
          {success ? <p role="status">{success}</p> : null}
          <form onSubmit={sendRequest} className="flex flex-wrap items-end gap-3">
            <div className="flex-1">
              <label htmlFor="friend-user-id" className="block text-sm font-medium">
                Username or user ID
              </label>
              <input
                id="friend-user-id"
                type="text"
                autoComplete="off"
                spellCheck={false}
                disabled={busy}
                value={identifierInput}
                onChange={(event) => setIdentifierInput(event.target.value)}
                placeholder="e.g. SN-7A29B4C86D1E035F or Julie123"
                className="mt-1 w-full rounded border border-line bg-surface px-3 py-2"
              />
              <p className="mt-1 text-sm text-ink-muted">Paste the User ID from their profile, or use their exact username.</p>
            </div>
            <Button type="submit" disabled={busy || !identifierInput.trim()}>
              Send request
            </Button>
          </form>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Friend Requests</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          {loading ? (
            <p role="status">Loading…</p>
          ) : friendRequests.incoming.length === 0 && friendRequests.outgoing.length === 0 ? (
            <EmptyState title="No friend requests" />
          ) : (
            <div className="space-y-4">
              {friendRequests.incoming.length > 0 ? (
                <div>
                  <h3 className="font-semibold">Incoming Requests</h3>
                  <ul className="mt-2 space-y-2">
                    {friendRequests.incoming.map((request) => (
                      <li
                        key={request.id}
                        className="flex flex-wrap items-center justify-between gap-3 rounded border border-line px-3 py-2"
                      >
                        <span>
                          <strong>{request.requester_username}</strong> wants to be your friend.
                        </span>
                        <span className="flex gap-2">
                          <Button
                            size="sm"
                            disabled={busy}
                            onClick={() =>
                              void runAction(() =>
                                api.post(`/friends/requests/${request.id}/accept`),
                              )
                            }
                          >
                            Accept
                          </Button>
                          <Button
                            size="sm"
                            variant="secondary"
                            disabled={busy}
                            onClick={() =>
                              void runAction(() =>
                                api.post(`/friends/requests/${request.id}/reject`),
                              )
                            }
                          >
                            Reject
                          </Button>
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}

              {friendRequests.outgoing.length > 0 ? (
                <div>
                  <h3 className="font-semibold">Outgoing Requests</h3>
                  <p className="text-sm text-ink-muted">Latest request status. Current friendships are listed below.</p>
                  <ul className="mt-2 space-y-2">
                    {friendRequests.outgoing.map((request) => (
                      <li key={request.id}>
                        <div className="flex flex-wrap items-center justify-between gap-3 rounded border border-line p-3">
                          <span>Request sent to <strong>{request.addressee_username}</strong> — <span className="font-medium">{
                            { PENDING: 'Pending', ACCEPTED: 'Accepted', REJECTED: 'Rejected' }[request.status]
                          }</span></span>
                          {request.status === 'REJECTED' && <Button type="button" size="sm" variant="secondary" disabled={busy}
                            onClick={() => void runAction(() => api.post('/friends/requests', request.addressee_public_id
                              ? { public_id: request.addressee_public_id } : { user_id: request.addressee_id }), 'Friend request sent.')}>
                            Send again
                          </Button>}
                        </div>
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}
            </div>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Friends</CardTitle>
        </CardHeader>
        <CardContent>
          {loading ? (
            <p role="status">Loading…</p>
          ) : friends.length === 0 ? (
            <EmptyState
              title="No friends yet"
              description="Send a request using a username or user ID to get started."
            />
          ) : (
            <ul className="space-y-2">
              {friends.map((friend) => (
                <li
                  key={friend.user_id}
                  className="flex flex-wrap items-center justify-between gap-3 rounded border border-line px-3 py-2"
                >
                  <span>
                    <Link className="font-semibold hover:underline" to={`/profile/${encodeURIComponent(friend.username)}`}>{friend.username}</Link>{friend.public_id && <span className="ml-2 text-sm text-ink-muted">{friend.public_id}</span>} · since{' '}
                    {new Date(friend.since).toLocaleDateString()}
                  </span>
                  <span className="flex gap-2">
                  <Button size="sm" disabled={busy || chat.busy} onClick={() => void chat.start(friend.user_id)}>Chat</Button>
                  <Button
                    size="sm"
                    variant="danger"
                    disabled={busy}
                    onClick={() =>
                      void runAction(() => api.delete(`/friends/${friend.user_id}`))
                    }
                  >
                    Remove
                  </Button>
                  </span>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
