# Right-side chat drawer and conversation tabs

## User behavior

- The header message icon shows a red numeric unread badge (99+ display cap).
- The icon opens the conversations overview in a drawer sliding in from the right. Friends/profile Chat buttons open the corresponding conversation directly.
- Each opened conversation has a tab named for the other user and its own unread badge. Opening the same conversation again reuses its tab.
- Close a tab to remove it from this browser's open tabs; this does not delete conversation history. Closing/reopening the drawer preserves the open tab list for the current signed-in session.
- Only one conversation body is mounted. Switching tabs, returning to the overview, or closing the drawer clears unsent input. Drafts are not written to the database or browser storage.
- Message history stays cached in memory while switching tabs. Changing accounts or unmounting the authenticated header clears all chat caches.
- Escape/backdrop/Close dismiss the drawer. It locks background scrolling, traps keyboard focus, restores focus to the icon, and supports arrow/Home/End navigation between tabs. The drawer fills the width on narrow screens.

## Messages and unread state

- Socket chat:message frames update unread badges and cached history immediately. REST/send/socket overlap is deduplicated by message ID.
- Only the selected conversation can request POST /conversations/{id}/read, after successful synchronization, while the document is visible and the history is at its bottom. Inactive tabs and scrolled-up history remain unread in the UI until viewed at the bottom.
- The existing backend read endpoint acknowledges through server time; this patch does not add a per-message acknowledgement bound. A concurrent arrival can still fall within that existing backend acknowledgement window.
- The legacy /messages page pauses read requests while the drawer covers it. Notification dropdowns close when opening chat; the notifications page pauses visibility acknowledgements while covered by the drawer.
- Incoming messages do not move a user who is reading older history to the bottom. Jump to latest messages resumes bottom-following. Loading older messages preserves scroll position.
- Presence and typing indicators use the existing WebSocket events. Send 403 errors preserve readable history and disable the composer until reopening the conversation.

## Recovery and compatibility

- Inbox and selected history refresh on socket reconnect, page focus/visibility, and every ten seconds as a fallback.
- Use after pagination when supported by the backend. Detect an ignored/unsupported after parameter and fall back to walking latest/before pages to the last REST checkpoint. This recovers gaps larger than 50 messages without depending on PR #46 being merged.
- Socket messages and send responses never advance the REST checkpoint, preventing them from skipping missed pages.
- Aborted or obsolete history requests do not populate another tab/account. Failed read requests show Retry rather than immediately retrying in a loop.
- Apply after the comments/feed compatibility and notification-bell patches. No server changes or database migrations are added here.

## Validation

- TypeScript typecheck, ESLint (zero warnings), and production build pass.
- 26 targeted tests pass across ChatMenu, chatMessages, chat store, NotificationMenu and Week2Pages.
- Full frontend suite: 213 passed, 6 failed. The same six pre-existing AppShell/MarketplacePages failures were reproduced on the baseline, caused by Node Request/jsdom AbortSignal incompatibility. This patch does not change the test environment.
- This patch changes only frontend behavior; backend tests were not rerun for this increment.

Suggested local checks:

```sh
make web-typecheck && make web-lint && make web-build
(cd packages/web && npx vitest run src/components/chat/ChatMenu.test.tsx src/lib/chatMessages.test.ts src/stores/chat.test.ts src/components/notifications/NotificationMenu.test.tsx src/pages/Week2Pages.test.tsx)
```

Manual two-user check: open Bob and Carol tabs; receive a message from Carol while viewing Bob; confirm Carol's badge stays visible until selecting Carol at the bottom. Repeat while scrolled up and while the browser tab is hidden. Disconnect, send more than 50 messages, reconnect and check for gaps/duplicates. Switch tabs with unsent text and confirm the input clears. Sign out/in as another user and confirm no earlier tabs/history remain.
