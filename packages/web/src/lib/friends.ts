import { api } from '@/lib/api'

type FriendRequest = {
  id: number
  requester_id: number
  requester_username: string
  addressee_id: number
  addressee_username: string
  status: 'PENDING' | 'ACCEPTED' | 'REJECTED'
  created_at: string
}

type FriendRequestList = {
  incoming: FriendRequest[]
  outgoing: FriendRequest[]
}

type Friend = {
  user_id: number
  username: string
  since: string
}

export type Relationship =
  | { kind: 'none' }
  | { kind: 'outgoing' }
  | { kind: 'incoming'; requestId: number }
  | { kind: 'friends' }

export async function getRelationship(userId: number): Promise<Relationship> {
  const [requests, friends] = await Promise.all([
    api.get<FriendRequestList>('/friends/requests'),
    api.get<Friend[]>('/friends'),
  ])
  if (friends.some((friend) => friend.user_id === userId)) return { kind: 'friends' }
  const incoming = requests.incoming.find((request) => request.requester_id === userId)
  if (incoming) return { kind: 'incoming', requestId: incoming.id }
  if (requests.outgoing.some((request) => request.addressee_id === userId)) {
    return { kind: 'outgoing' }
  }
  return { kind: 'none' }
}

export function sendFriendRequest(userId: number) {
  return api.post('/friends/requests', { user_id: userId })
}

export function acceptFriendRequest(requestId: number) {
  return api.post(`/friends/requests/${requestId}/accept`)
}

export function rejectFriendRequest(requestId: number) {
  return api.post(`/friends/requests/${requestId}/reject`)
}

export function removeFriend(userId: number) {
  return api.delete(`/friends/${userId}`)
}
