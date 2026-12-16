# Feed, Share and Profile content handoff

Owner: B / Julie (backend, permissions, migration); A integrates Feed/Profile UI.
Baseline: feat/events-foundation at d634585, PR #41. This increment depends on
Event and migration d570659fcbb8; do not apply it to an older master without that
foundation. It adds shares migration f12a67b83c90 and six endpoints. Existing
/api/posts and profile reads keep their current response shapes.

## 1. Access policy and product scope

- Every endpoint requires an active, verified session. POST/DELETE use the
  existing trusted-Origin check and error envelope.
- Personal posts and shares are visible to their author and accepted friends.
  Pending/rejected requests grant no access. Unfriend removes access immediately
  on subsequent requests, including when a previously issued cursor is reused.
- A share references an ARTICLE or EVENT, never copies its body/files or grants
  new source permissions. Published articles and events are independently readable
  by logged-in users under their existing rules. Draft articles are never shared
  or included in Profile's public-content list, even for the author; use Blog's
  existing scope=mine for drafts.
- Account disabling hides posts/shares by that account and source articles/events
  belonging to it. Post reads, comments and media use the same active-author check.
- Profile's friends list is visible only to the account owner and accepted
  friends; staff roles do not bypass that privacy rule. Responses exclude email,
  credentials, account roles and sessions. Online presence remains Jinks' work.
- Feed contains personal posts and EXPLICIT article/event shares. Publishing an
  article or creating an event alone does not insert a Feed item. Profile contains
  that user's personal posts, published articles, created events and explicit shares.
- Communities are not implemented on this baseline. scope=all and scope=friends
  currently have the same audience; scope=communities is rejected (422), not
  presented as a completed empty feed. D must extend central content permissions
  before community items are enabled. Marketplace sharing is outside this batch.

## 2. Routes and identifiers

| Method | Route | Response |
|---|---|---|
| GET | /api/feed | TimelinePage |
| POST | /api/shares | TimelineItem; 201 new, 200 same existing share |
| DELETE | /api/shares/{share_id} | 204; own share only |
| GET | /api/posts/{post_id} | Existing PostResponse, 404 if inaccessible |
| GET | /api/users/{user_id}/content | TimelinePage, filtered for the visitor |
| GET | /api/users/{user_id}/friends | Paginated public friend summaries |

Path and target IDs are positive 32-bit INTERNAL IDs. Resolve public user IDs or
usernames using the existing Profile endpoints first, then use response.id.
Timeline keys include the resource kind (post:12, share:12, article:12, event:12),
so different tables can use the same numeric ID without React-key collisions.

## 3. Share writes and lifecycle

```json
{"target_type":"ARTICLE","target_id":12,"body":"Worth reading"}
```

target_type is exactly ARTICLE or EVENT; target_id is a strict integer; body is
optional, trimmed, up to 2000 characters. Extra author_id/visibility fields are
rejected. All shares currently have the same friends-only audience as personal
posts. Target IDs refer to the original resource, not a media ID or another share.

Only published articles with active authors and events with active organizers
can be shared. Unknown, draft or hidden sources return 404. Creating a NEW share
of a cancelled event returns 409. An existing share reflects later cancellation
with status=CANCELLED; it is not shown as an active RSVP invitation.

One share per author/target pair. Retrying the same payload returns the existing
item (200), preserving its creation time. A different body for an existing share
returns 409; remove the share first to change the accompanying text. Source row
locking plus unique constraints make concurrent identical requests 201/200 with
one persisted share. The share author is taken only from the session.

DELETE removes only the author's share. Unknown/already deleted returns 204;
another user's share returns 403. The original article/event and its cover remain.
Deleting the original source physically cascades its share references. If an
article becomes unpublished or a source author is disabled, existing shares are
filtered out of reads. No stale title/body snapshot leaks through Profile or Feed.

Shares do not duplicate or own media references: the source remains responsible
for cover binding, replacement and cleanup. Removing a share does not release a
cover still used by the source. Normal media access remains authenticated and
must be authorized by at least one valid reference. No new share notifications,
reactions or comments are introduced; current interaction endpoints target posts.

## 4. Timeline format and keyset pagination

GET /api/feed accepts scope=all|friends (default all), type=all|post|article|event|share,
limit=1..100 (default 20), and optional before cursor. Profile content has the
same type/limit/before parameters, without scope.

type=article includes article shares and, on Profile, original published articles;
type=event similarly includes event shares/originals. Feed has no original
ARTICLE/EVENT items, so these filters there select shares of that target type.
type=share includes only shares; type=post includes only personal posts.

```json
{
  "items": [
    {
      "key":"share:5",
      "kind":"SHARE",
      "id":5,
      "author":{"id":7,"public_id":"SN-7A29B4C86D1E035F","username":"Julie123","avatar_url":null},
      "created_at":"2026-12-11T12:00:00Z",
      "body":"Worth reading",
      "post":null,
      "target":{
        "type":"ARTICLE","id":12,
        "author":{"id":9,"public_id":"SN-19CE891E18D8D039","username":"Jinks","avatar_url":null},
        "title":"Example article","summary":"Short introduction",
        "url":"/blog/example-article","cover_url":null,"status":"PUBLISHED",
        "starts_at":null,"ends_at":null,"location":null
      }
    }
  ],
  "next_cursor":null,
  "has_more":false
}
```

kind is POST, SHARE, ARTICLE or EVENT. author is the timeline actor (the sharer for
a SHARE); target.author is the original author/organizer. POST includes the
existing PostResponse in post, with counts and liked_by_me; target is null.
ARTICLE/EVENT/SHARE include a live target preview; post is null. Event previews
also include starts_at, ends_at, location and SCHEDULED/CANCELLED status. Render
body/summary as text or with the existing safe Markdown renderer, never raw HTML.

Sort is descending (timeline timestamp, fixed kind rank, record ID). Timestamps:
post/share/event creation time, original article publication time. Editing a
source does not bump its share. IDs break ties even when timestamps are equal.
Use the returned next_cursor verbatim as before to continue. No total or page
number is promised for changing timelines. Count/permission filtering happens
before limit; hydration batches resource/user/media/like lookups for the page.

Cursors are query-bound to viewer, Profile owner, type and scope. Changing filters
or users requires starting over. Cursors are not authorization tokens: every
request reapplies current permissions. Malformed, mismatched and out-of-range
cursors return 422. A concurrent deletion/revocation can shorten a page; the
cursor still advances past consumed rows without repeating earlier items.

## 5. Profile friends and post detail

GET /api/users/7/friends?page=1&limit=20 returns:

```json
{"items":[{"id":9,"public_id":"SN-19CE891E18D8D039","username":"Jinks","avatar_url":null,"since":"2026-12-11T12:00:00Z"}],"total":1,"page":1,"limit":20,"has_more":false}
```

The list excludes inactive users, sorts friendship creation descending then
friendship ID descending, and enforces owner/friend access (403 otherwise).
Inactive or missing Profile owners return 404. Profile content may still expose
published articles/events to non-friends because those sources are readable to
logged-in users; private personal posts/shares remain filtered out.

GET /api/posts/{id} returns the same post/media/like fields as the old list, and
reuses find_readable_post. Missing, disabled-author and non-friend posts return
404. Notification/Profile links can fetch this endpoint without leaking content.

## 6. Frontend handoff and rollout

New wire types: packages/web/src/types/feed.ts.
New API functions: packages/web/src/lib/feed.ts exports getFeed, createShare,
removeShare, getPost, getProfileContent and getProfileFriends. They reuse api.ts
and credential/error handling. No existing Feed/Profile page is switched yet.

A's integration checklist:

1. Replace Feed's /posts-only read with getFeed; render by item.kind and use key.
2. Load more with next_cursor; reset on account/filter changes and deduplicate keys.
3. Add Share actions to published Blog and readable non-cancelled Event pages;
   send the original ID. Remove-share actions use the share's ID, not target.id.
4. Add Profile content/friend sections; handle filtered empty lists and 403 on
   friend-list access without presenting it as an account loading failure.
5. Link POST cards/notifications to a detail component using getPost. Article and
   Event target.url use the existing planned Blog/Event page paths.
6. After share, deletion, unfriend or profile changes, invalidate relevant query
   caches. Never treat cached can-view state as server authorization.

D's later community integration must extend the shared post/source read rules,
Feed branch/filter logic, media reads and acceptance tests in one PR. Do not
enable a fake community tab before real membership/content exists.

Migration: make up && make migrate && make test. The new revision creates only
shares and constraints/indexes; it neither renames nor rewrites existing posts,
articles, events or accounts. Existing clients remain compatible.

Manual acceptance with A/B friends and unrelated C:

- A posts text/image; B can read single detail and Feed, C cannot.
- C publishes an article/event; it does not auto-appear on A/B Feed.
- A explicitly shares C's published article; B sees it, C does not see A's private
  share wrapper. C may still read their original source independently.
- A removes the share: the source and its cover still exist.
- A/B unfriend: private Feed/Profile posts and shares disappear immediately.
- Non-friend C sees only A's published originals on Profile, not private posts;
  C cannot read A's friends list. Drafts never appear on any Profile timeline.
- Edit/cancel/delete source content and reload: cards reflect the current source
  or disappear when unreadable. Exercise multiple cursor pages and equal times.

## 7. Validation performed on this increment

- 30 new tests in test_feed_profile.py, including a real independent-transaction
  duplicate-share race that observes PostgreSQL blocking.
- Full backend suite: 240 passed on the PR #41 baseline plus this increment.
- Alembic check: no new upgrade operations detected after applying the migration
  in the disposable test schema.
- Frontend typecheck and lint passed for the new DTO/client files.
- Existing Feed/Profile pages are intentionally not switched; the manual UI
  acceptance above is follow-up work for A, not a completed browser test claim.

## 8. Integration with current master (2026-12-16)

Update this branch with master, including OAuth #45, chat recovery #46 and the
notification read-all endpoint #49. OAuth revision e3e04c35769e and shares
revision f12a67b83c90 both descend from d570659fcbb8; their combined graph needs
the no-op merge revision 8bc42a61d790. Keep both published parent revisions.
The resulting branch has one Alembic head and requires no data deletion or stamp.

Verified upgrade paths: empty database, OAuth-only head, shares-only head, and
both parent heads. Each converges to 8bc42a61d790, passes alembic check, and retains
existing users, OAuth bindings and shares where present. Feed/Profile, OAuth and
read-all regression tests: 52 passed on this integrated branch.

The social-interactions branch (#48) already has newer article-comment revisions.
Do not point a database upgraded on that branch at this older branch and run
upgrade head: its newer revision files are absent here. Run make test to validate
this branch in its disposable schema. After merging this PR into #48, inspect
alembic heads again and merge the new heads before applying migrations there.
