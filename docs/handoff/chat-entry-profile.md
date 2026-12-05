# Chat entry points and friend profiles — 2026-12-05

Incremental patch for the previous `transcendence-week2-integration.patch`
(local baseline `c8dbe70`). Apply that integration patch first if it is not already
installed. This change has no backend, dependency or database migration changes.

## Behavior

- Messages is removed from desktop/mobile primary navigation.
- Authenticated users get a message icon next to their account avatar, including
  on mobile. Click it to expand the inbox and select a conversation **inside the
  panel**. Closing the panel does not change the page behind it.
- Any unread conversation messages produce a red dot. The accessible button label
  also announces the total unread message count. Merely opening the inbox does
  not mark any conversation read.
- Friends list usernames are now links to `/profile/{username}`; Chat sits next
  to Remove and calls the existing `POST /api/conversations` with `user_id`.
  The returned conversation opens in the header panel without navigating away.
- A friend's Profile shows Chat and Remove next to the profile header. Your own
  Profile shows Edit profile; a non-friend's Profile has neither friend action.
- The Profile API already permits other authenticated users to view basic profile
  information. The missing friend-list link was the entry-point problem in the
  previous implementation; ownership of edit/upload controls remains unchanged.
- Profile relationship information comes from `GET /api/friends`. Backend checks
  still decide whether chat creation/sending/removal is authorized.
- A 403 when sending disables the composer and keeps the existing history and
  error visible. Basic profile information remains readable after removing a
  friend; friends-only feed/image restrictions are unchanged.

## Updates and read state

Until Jinks' domain delivery is integrated, the icon and visible message panel
refetch through REST every 5 seconds and on focus. Closing the panel stops its
history polling. A hidden tab neither polls nor marks its conversation read.
Opening a conversation marks it read and refreshes the header count; subsequent
visible message refreshes mark arrivals read. Drafts and older loaded history are
retained across refreshes and message IDs are deduplicated.

Logout/account replacement unmounts the account's header panel, stops its polling,
aborts unread requests, and clears the global open-conversation state. Late
conversation-start responses do not open a chat under a different account.

`feat/chat-realtime` was inspected at `720762919af4a123e4965615cd585e05425ea3bd`.
It adds socket connection/hub infrastructure, but does not yet attach message
sending to delivery. This patch does not change that branch or its event format.
The header refreshes counts on socket reconnect; adding domain event invalidation
can replace polling once its contract is agreed.

Legacy `/messages` and `/messages/:conversationId` URLs still work for existing
links. They have no primary-navigation entry. No extra storage or chat API was added.

## Apply and verify

From the branch containing the previous integration patch:

```bash
git apply --check ~/Downloads/transcendence-chat-entry-profile.patch &&
git apply ~/Downloads/transcendence-chat-entry-profile.patch
make web-test
```

A running Vite dev server should refresh automatically; otherwise run `make dev-all`.
Use real API mode, not mocks. If the preceding integration patch was not installed,
apply it and run its migrations before testing these chat entry points.

| Action | Expected |
| --- | --- |
| Open Friends; click a friend's username | Their basic Profile opens; Chat/Remove appear; Edit profile is absent. |
| Click Chat beside Remove in Friends or Profile | Existing/new conversation opens in the header panel; background page stays in place. |
| Send from A; leave B's panel closed | B's header gets a red dot within about 5 seconds while B's tab is visible. |
| B clicks the icon | Inbox lists conversation and unread count; opening inbox alone leaves the unread state intact. |
| B selects A's conversation | History appears; it becomes read; red dot disappears if no other unread messages remain. |
| Type an unsent draft and wait through refresh | Draft stays intact; incoming messages do not duplicate. |
| Close by button, Escape, or outside click | Panel closes; Escape/Close return focus to the icon. |
| Switch away from the tab while a conversation is open | New messages remain unread until the tab is visible and history refetches. |
| Remove friend and attempt sending | Backend rejects; composer disables on 403; previous history remains readable. |
| Log out and sign in as another user | Previous account's open conversation/history is not carried into the new header. |

Verification: 148 frontend tests passed; TypeScript, ESLint and production build passed. No new
manual-browser pass is claimed; run the two-user steps above on the local app.
