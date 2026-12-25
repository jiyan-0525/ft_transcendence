# Community API contract and D handoff

Owner: B / Julie (contract, permission and storage review)
Implementation owner: D (community backend, migration, tests and UI integration)
Date: 2026-12-11
Status: implemented. Backend: PRs #53, #61 and #64; frontend: PR #67.
PUBLIC-only with direct joining, confirmed by the team on 2026-12-11.
OWNER/MEMBER roles and independent Events are confirmed.

## 1. Scope and decisions

- Communities have exactly two scoped roles: OWNER and MEMBER. Platform
  ADMIN/MODERATOR/USER are separate; being staff does not create membership or
  ownership. Do not add a community MODERATOR role or arbitrary role-assignment API.
- A community has one owner. Creating it adds that user as an active OWNER member.
  The owner counts toward member_count. Transfer ownership before leaving.
- Any active, verified, logged-in user can create multiple communities. Membership
  is independent of friendship. All routes require the existing session.
- Events remain independent resources: no community membership check for event
  creation, viewing or RSVP; no community_id added to Events in this contract.
- Use existing auth, media, notification and error helpers. This is a contract,
  not a claim that the community backend has already shipped.

### Confirmed visibility and joining policy

PUBLIC means discoverable to logged-in users. The description/member count can
be read before joining; community posts and the member roster require membership.
It does NOT mean anonymous internet access or public access to post images.

All communities are PUBLIC. Users search by community name or community ID and
click Join; membership takes effect immediately, without an application,
invitation or OWNER review. Do not implement approval queues or invitation APIs.
The existing removal restriction still applies to a user marked REMOVED.

Retain visibility in DTOs for compatibility, but its only supported value is
PUBLIC. POST may omit it (default PUBLIC); explicit PUBLIC is also accepted.
PRIVATE and any other value return 422. There is no visibility selector or
visibility-changing operation in the UI. PATCH accepts name/description only.

## 2. Permission matrix (PUBLIC flow)

| Action | Logged-in non-member | MEMBER | OWNER |
|---|---|---|---|
| List/find/read community introduction | Yes | Yes | Yes |
| Join | Yes, unless removed | Already joined: no-op | Already joined: no-op |
| Read roster, community posts/comments/images | No | Yes | Yes |
| Publish, comment, like | No | Yes | Yes |
| Edit own community post/comment | No | Yes | Yes |
| Delete own community post/comment | No | Yes | Yes |
| Delete another member's community post/comment | No | No | Yes, in this community only |
| Edit someone else's post/comment | No | No | No |
| Edit/archive community, remove members, transfer ownership | No | No | Yes |
| Leave | No-op | Yes | 409 until ownership is transferred |

Platform-wide content moderation is a separate B task. Normal community reads
must not acquire staff bypasses; this contract grants no access to private chats.
If owner-account disabling/deletion is implemented, B/D must agree a transfer or
freeze policy before allowing it to leave a community without a usable owner.

## 3. Shared API conventions

- Base URL /api; session cookie and credentials: include; existing Origin check
  on POST/PATCH/DELETE. Unverified or inactive sessions use existing auth rules.
- Errors: {"error":{"code":"FORBIDDEN","message":"...","requestId":"..."}}.
  Keep existing codes. Frontend uses ApiError; do not introduce a second envelope.
- Success returns the object directly, or the page envelope below. 204 has no body.
- IDs: positive 32-bit integers. Slug: immutable, server-generated, lowercase ASCII
  letters/digits/hyphens, 3-80 characters. Add a suffix on collisions. Renaming a
  community does not change its slug; archived slugs remain reserved.
- Name: trimmed 3-80 characters; description: trimmed 0-2000 characters.
- page: integer 1..1000000; limit: integer 1..100, default 20. Empty pages return
  items=[], the actual total and has_more=false. Sort plus ID tie-breaker is stable.
- List and roster use the same envelope as Events:

```json
{"items": [], "total": 0, "page": 1, "limit": 20, "has_more": false}
```

## 4. Community and member responses

Community object (retain existing frontend field names):

```json
{
  "id": 12,
  "owner_id": 7,
  "owner_username": "Julie123",
  "name": "Board Games",
  "slug": "board-games-a83c",
  "description": "Weekly board-game discussions.",
  "visibility": "PUBLIC",
  "member_count": 3,
  "viewer_role": "MEMBER",
  "created_at": "2026-12-11T12:00:00Z"
}
```

viewer_role is OWNER, MEMBER or null, scoped to the current session. A removed or
former member gets null; it must never be copied from a client-supplied role.
member_count counts active memberships, including the owner.

Roster item:

```json
{
  "user_id": 9,
  "public_id": "SN-7A29B4C86D1E035F",
  "username": "Jinks",
  "avatar_url": null,
  "role": "MEMBER",
  "joined_at": "2026-12-11T12:05:00Z"
}
```

No email, password, session information or private account fields are exposed.
The roster contains active members only. PUBLIC member lists are still members-only.

## 5. Ten community lifecycle endpoints

| Method | Route | Request / query | Success |
|---|---|---|---|
| GET | /api/communities | q, scope=all\|joined\|owned, sort=newest\|name, page, limit | 200 page of Community |
| POST | /api/communities | name, description; optional visibility=PUBLIC | 201 Community; creator is OWNER |
| GET | /api/communities/{slug} | None | 200 Community |
| PATCH | /api/communities/{slug} | Partial name/description | 200 Community |
| DELETE | /api/communities/{slug} | None | 204; archive, not physical deletion |
| POST | /api/communities/{slug}/join | Empty body | 200 Community; direct join for PUBLIC |
| POST | /api/communities/{slug}/leave | Empty body | 204 |
| GET | /api/communities/{slug}/members | page, limit | 200 page of Member |
| DELETE | /api/communities/{slug}/members/{user_id} | None | 204 |
| POST | /api/communities/{slug}/transfer-ownership | user_id | 200 Community |

### List and search

q is trimmed, maximum 120 characters. Match community names case-insensitively
by substring; SQL wildcard characters are escaped. If q consists only of ASCII
digits representing a positive 32-bit integer, ALSO match the exact community
id. For example, q=12 matches id 12 as well as a name containing "12"; it does
not perform an ID substring search. Oversized numeric strings are treated as
name text, never passed to an integer comparison that can overflow. Empty q
means no search filter. ID is Community.id, not an owner's user ID or user public_id.

Examples: GET /api/communities?q=Board&page=1&limit=20 and
GET /api/communities?q=12. Results include id and slug; clicking Join calls
POST /api/communities/{returned_slug}/join. Existing detail/join URLs continue
to use slugs; no extra by-ID route is required for ID search.

scope=joined includes active OWNER/MEMBER memberships; scope=owned includes only
communities currently owned by the user. Defaults: scope=all, sort=newest, page=1,
limit=20. newest sorts created_at descending then id descending; name sorts
lowercase name ascending then id ascending. Apply access filters BEFORE total
and pagination. Archived communities are excluded.

### Creation and partial editing

```json
{"name":"Board Games","description":"Weekly discussions.","visibility":"PUBLIC"}
```

Reject extra owner_id, member_count and role fields (422). Create the community
and owner membership atomically. PATCH rejects an empty body and explicit nulls;
omitted fields are unchanged. slug and owner_id are not editable through PATCH.
The optional creation visibility is PUBLIC only; PATCH visibility is an extra
field and returns 422. The Community response always contains visibility=PUBLIC.

### Join, leave and removal

- PUBLIC direct join is idempotent: first/repeated join returns 200 with the
  current Community. One active membership per (community_id, user_id).
- Leaving is idempotent (204), keeps a LEFT history row and immediately removes
  community-content access. A voluntarily departed member can rejoin.
- OWNER leaving or attempting to remove themselves returns 409. Transfer first.
- Owner removal marks REMOVED, revokes membership/access and returns 204. Repeating
  removal returns 204 without another notice. A never-member or LEFT member
  returns 404. REMOVED cannot immediately bypass removal by calling join (403).
  Reinstatement is outside the first ten-endpoint scope.
- Former members' posts remain with their attribution; membership loss does not
  delete their content. Even authors must be active members to use community
  post/comment editing endpoints. OWN media preview remains the existing uploader
  privilege; it does not restore access to other members' community content.

### Ownership transfer

```json
{"user_id":9}
```

Target must be a different active MEMBER with an active account in this community.
Target self or a known user who is not an eligible member returns 409; an unknown
user ID returns 404. Update owner_id, old owner's role to MEMBER and new owner's
role to OWNER in one transaction. Return the Community as seen by the old owner
(viewer_role=MEMBER). The old owner may then leave. No OWNER-less intermediate
state may become visible after commit.

### Archive policy

DELETE is a soft archive: record archived_at and retain memberships, posts,
comments and file references for the later retention policy. The first version
does not physically cascade-delete content, reuse the slug or expose unarchive.
Normal lists, detail, roster, feed, search and community-only image reads exclude
archived communities (404 on direct reads). The same owner repeating DELETE
receives 204; a non-owner cannot archive it. D must check all resource reads,
not merely hide the community card. Existing independently authorized references
(for example a shared avatar) continue to authorize their own media access.

## 6. Community posts: reuse writes, add one paginated read route

The ten lifecycle routes do not provide the community's content list. Add:

GET /api/communities/{slug}/posts?page=1&limit=20

This returns a page of existing Post DTOs, sorted created_at descending and id
descending, for active members only. A known PUBLIC community returns 403 to a
non-member. This separate read avoids changing the existing array response of
GET /api/posts, which existing Feed clients already consume.

Reuse POST /api/posts with an optional community_id:

```json
{"body":"First community post","media_ids":[31],"community_id":12}
```

No community_id means the existing personal/friends-only post. A community_id
requires active membership and an active community. Do not accept client-supplied
authors or move an existing post between personal/community scopes via PATCH.
The existing personal GET /api/posts excludes community posts; the future mixed
Feed will include them using explicit scope and permission checks.

Extend the common post-read authorization used by post detail, comments, likes,
media, future Profile lists, Feed, shares and search. For a community post, active
membership AND an active community are required; friendship with its author does
not bypass membership. COMMENT/LIKE/UNLIKE must check the same rule on the server.
An inaccessible post, comment or image should return 404 without its body or URL.

All images continue through POST /api/media and GET /api/media/{id}. Attach only
the author's own uploads, use storage_lock/bind_media/release_media and include
community visibility in shared_post reads. Leave/removal/archive immediately
ends authorization through that community; no unauthenticated static image URLs.
Already downloaded bytes cannot be revoked. Preserve valid references and do not
delete shared files solely because one member leaves.

## 7. Data, transactions and notifications

Suggested minimum model:

- communities: id, owner_id, unique slug, name, description, visibility
  (NOT NULL, default PUBLIC, CHECK visibility = 'PUBLIC'), created_at, updated_at,
  archived_at.
- community_members: id, community_id, user_id, role (OWNER/MEMBER), status
  (ACTIVE/LEFT/REMOVED), joined_at, updated_at. Unique community/user pair.
- posts: nullable community_id referencing communities; retain existing personal
  post fields and media relationships. Add query indexes for community/time/ID.

Use a unique partial index for at most one ACTIVE OWNER per community and a
transaction invariant ensuring owner_id matches that membership. The index
alone does not ensure an owner exists. Calculate active counts consistently.

Join/leave/remove/transfer/archive lock the parent Community row before checking
and mutating membership. Community-content writes use the same authorization
lock order so a concurrent removal/archive cannot authorize a later write using
stale membership. For file binding: storage lock before community row lock.
Test both orders of conflicting operations with independent transactions.

Use the common notify helper in the domain transaction; never commit inside a
helper or directly push sockets before commit. Proposed baseline triggers:

| Kind | Recipient | resource_id |
|---|---|---|
| community_joined | OWNER, on an actual new/rejoined membership | Community ID |
| community_removed | Removed member | Community ID |
| community_owner_transferred | New owner | Community ID |
| community_archived | Active members immediately before archive | Community ID |

No self-notifications, no notices for duplicate actions; voluntary leave sends
none. After archive/removal the notification must show an unavailable or joinable
target rather than disclose inaccessible post content. Jinks owns delivery; D
owns triggers/recipients, and B reviews atomicity and privacy.

## 8. Errors and acceptance checklist

| HTTP | Existing code | Typical case |
|---|---|---|
| 401 | UNAUTHENTICATED | Missing, expired, inactive or unverified login |
| 403 | FORBIDDEN | Wrong Origin; non-owner management; known PUBLIC roster needs membership; removed user rejoins |
| 404 | NOT_FOUND | Unknown/archived community; inaccessible post/image; no active removal target |
| 409 | CONFLICT | OWNER leaves/removes self; ineligible ownership transfer |
| 422 | INVALID_PAYLOAD | Invalid fields/IDs/pagination; extra role/owner fields; unsupported visibility |

- [x] Clean migration; existing accounts/posts/media survive; one owner on create.
- [x] A creates; B sees introduction but not posts/roster before joining.
- [x] Search by partial name and exact numeric ID returns the expected community;
      archived communities are excluded, and huge numeric queries do not crash.
- [x] B joins twice: one membership and one join notice; active count is correct.
      First join is immediate, with no pending request or OWNER approval.
- [x] B posts an image; member C can read, non-member D cannot read through post,
      comments, likes, raw media, Feed/Profile or search routes.
- [x] B leaves: access is lost; B can voluntarily rejoin. OWNER cannot leave first.
- [x] A removes B: membership ends, notice persists, direct rejoin is denied.
- [x] Transfer to a non-member fails; transfer to an active member succeeds;
      former owner loses owner powers and may leave; exactly one owner remains.
- [x] Archive retains data but removes normal access, including image-only URLs.
- [x] No-op requests, duplicate actions and self-actions do not duplicate notices.
- [x] Independent-transaction tests: two joins, transfer vs leave/remove, archive
      vs join/post, removal vs post/comment/like; no invalid final ownership/access.
- [x] Notification failure rolls back the domain mutation; no premature pushes.
- [x] PRIVATE creation is rejected; visibility is PUBLIC in responses, and the UI
      exposes neither a visibility selector nor an application/approval workflow.

## 9. D task pack and files to align

1. Review this contract with B and sign off; PUBLIC/direct join is already confirmed.
2. Implement models/migration and PUBLIC create/list/detail plus owner membership.
3. Implement membership, transfer/archive and permissions with tests.
4. Integrate community posts/media and notifications; test negative access paths.
5. Connect Communities pages using A's shared components and real API mode.

Update these existing frontend files together in the implementation PR:

- packages/web/src/types/communities.ts: retain OWNER/MEMBER; add page types,
  public_id on member DTO; CommunityVisibility becomes the literal 'PUBLIC'.
- packages/web/src/lib/communities.ts: list/members return page envelopes instead
  of arrays; add filters and update/archive/remove/transfer/post-list functions.
- packages/web/src/lib/mock/communities.ts: mirror page envelopes, viewer roles,
  counts and ownership transitions; no contradictory identities or fake privileges.
- docs/handoff/week3-handoff-de.md: remove obsolete community moderator wording;
  state D implements communities and B supplies contracts/reviews. Link this file.

Test real mode with VITE_USE_MOCKS=false. A mock route or client-side hidden button
is not permission enforcement. Reuse shared components, API error handling and
media helpers. Do not reimplement Events, auth, media storage or WebSocket delivery.

Visibility decision: team confirmed PUBLIC with direct join on 2026-12-11.
API sign-off: B/Julie ___; D julcalde (2026-12-25); implementation PRs #53, #61, #64 (backend), #67 (frontend)
