# PR for the version already pushed

Base: `master` · Compare: `feat/media-storage`

Title: **feat: integrate shared media, profiles and Week 2 social flows**

## Description

Adds shared image storage and access control, Profile viewing/editing and header
avatar synchronization, stable public user IDs, friend-request status handling,
and friends-only posts/images/comments/likes. Friends and Profile provide Chat
entry points; the header inbox shows unread messages and opens conversations.

Reuses the comments/likes implementation from #29 and chat REST from #31, plus
persistent friend/interaction notifications. Live delivery and presence remain
pending with Jinks; current message updates use REST polling.

## Validation

- 76 backend tests and 148 frontend tests passed locally for this version.
- Typecheck, lint and frontend build passed.
- Media and master Profile migration paths were checked.
- CI, second-member review and the final two-user browser acceptance remain required.

## Review focus

- Resolve overlapping implementation/migration files with #29 and #31 before merging.
- Keep shared `/api/media` bindings and friends-only attachment/interaction access.
- Keep one WebSocket endpoint/hub when integrating `feat/chat-realtime`.

The new account verification/reset and administration work is a separate follow-up
branch; do not describe it as part of this already-pushed version.
