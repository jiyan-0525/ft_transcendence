# Comment counts and blog discussions

Branch: `feat/social-interactions`. Base: master `5d0ec80` (includes GitHub OAuth and presence).
This increment delivers the first two changes: comment counts and blog comments.
Notification dropdown and chat drawer/tabs are separate follow-ups on this branch.

## Behavior

- Post and article responses include `comment_count`, including list and mutation responses.
  Totals count active-author comments and are not limited to the loaded discussion page.
- Blog list cards link to the discussion. Published article details open their discussion;
  drafts show a publish-first notice. Any active signed-in user can comment on published
  articles, independently of friendship. Missing/draft/inactive-author sources return 404.
- Single-level plain-text comments, trimmed, 1..500 characters. Authorship comes from
  the session. Author, ADMIN and MODERATOR can delete; owning an article alone does
  not confer permission to delete other people's comments.
- Existing post comment routes and array responses remain compatible. Discussions
  load 50 comments at a time; `after` is an integer ID position. Queries retain the
  parent and visibility filters. Deleting the cursor does not prevent further paging.
- Successful writes update the displayed count; failed writes keep the count and input.
  New comments do not move the paging cursor past unloaded comments. Other clients'
  changes are reflected on refresh; live comment-count broadcasts are not part of this batch.
- Article comments use the existing `comments` table and `DELETE /api/comments/{id}`.
  Exactly one of post_id/article_id must be set. Deleting a source cascades its comments.
- `article_commented` notifications target the article author, suppress self-notices,
  and commit atomically with the comment. The current Notifications page gains the label
  and article link. Later dropdown work must preserve this notification kind.

## API additions

| Method | Route | Response |
|---|---|---|
| GET | `/api/articles/{article_id}/comments?limit=50&after=123` | Array, ascending ID, active authors only |
| POST | `/api/articles/{article_id}/comments` | 201 Comment; body `{ "body": "..." }` |
| DELETE | `/api/comments/{comment_id}` | 204; shared post/article deletion |

Post and article comments include nullable `post_id` and `article_id`. Mutations use
trusted-Origin checks. Positive IDs/positions are restricted to PostgreSQL int4 range.
The total remains the resource's `comment_count`, not the array length.

## Migration and branch integration

`71cd9e582a40_article_comments` follows OAuth revision `e3e04c35769e`. It preserves
all existing post comments. Downgrade refuses to discard existing article comments.

PR #43 is still a separate dependency under review. Its new Feed builds its own
PostResponse and article previews, so apply the companion `transcendence-comments-feed43.patch`
after merging #43. That patch adds batch counts to Feed/Profile previews and DTOs.
It does not include or merge #43 itself.

After merging branches with migrations (including #43 and admin completion), inspect
`alembic heads`. If there are multiple heads, create a merge revision on this branch
with `alembic merge heads -m "merge social interaction migrations"`, then run upgrade
and metadata checks. Do not edit revisions that have already been applied elsewhere.

The pending admin completion branch currently joins comments to posts for moderation.
Extend that moderation query to include article comments when integrating it, and keep
its deleted/inactive-author privacy policy. Do not treat article comments as posts.

## Verification

```sh
make up
make migrate
make test
make web-typecheck
make web-lint
make web-test
make web-build
```

Manual: publish a blog article, comment from a second account, confirm count and
notification, delete as comment author/moderator, refresh, and confirm the draft
has no discussion. Repeat with a personal post. Exercise more than 50 comments.

Validation on the delivered master baseline:

- Full backend suite: 250 passed on a disposable PostgreSQL 16 database.
- Migration upgrade, metadata check, preservation of a pre-existing post comment,
  and downgrade/upgrade with only legacy post comments: passed.
- Related frontend tests (discussion, article, blog, feed media): 13 passed.
- Frontend typecheck, lint and production build: passed.
- Full frontend run: 196 passed, 6 failed. The same six AppShell/Marketplace failures
  reproduce on untouched master 5d0ec80 (Node 24 / jsdom AbortSignal realm mismatch).
  The existing admin-completion branch carries separate test-environment work;
  this patch does not change those unrelated test settings.
