# Media storage review follow-up

Baseline: PR #32 commit `045516d`. Apply this on the media PR branch, not on the
uncommitted account-security worktree. No external PR is merged by this patch.

## Behavior

- Exclusive file creation succeeds before the upload exception cleanup starts.
  An existing UUID path is never removed if opening it fails. A regression test
  forces this collision; another existing test covers a failed database commit.
- Upload attempts, including malformed images and later quota/storage failures,
  count in a persistent per-user database window: default 10 attempts / 60 seconds.
  Excess attempts return 429 with Retry-After. Counters survive process restarts.
  The limiter runs before decoding, after session and Origin validation. Multipart
  parsing still happens in the ASGI framework; this is not a request-body ingress
  limiter. Configure reverse-proxy/network limits for an internet-facing service.
- Per-user quota defaults: 100 MiB and 200 files. Unused files still count until
  actually collected. Quota exhaustion returns 409. Global metadata-backed storage
  budget defaults to 1 GiB, with a 256 MiB filesystem free-space reserve; storage
  exhaustion returns 503. These are small public-test defaults, not user-plan rules.
- A PostgreSQL transaction advisory lock serializes short storage writes, domain
  bindings and collection across workers. Decoding happens outside the lock. This
  prevents concurrent uploads from both passing the same quota and collection
  racing with a new avatar/post binding. Future media-using modules must participate
  in the same locking and reference checks.
- Unattached uploads get an age marker. Binding an avatar/post clears it. Removing
  the last reference starts a fresh retention period. Reusing the same image in
  several posts or as an avatar preserves it until every reference is removed.
- Collection runs automatically while the API is running, once per hour in batches
  of 50 after a 24-hour unused retention period. This also covers abandoned uploads.
  References are checked again under the storage lock. A stale marker cannot
  override a live reference. Unlink errors retain metadata for retry. Missing files
  can have their unused rows removed. Old UUID-named loose files from interrupted
  uploads are collected too; unknown names and symlinks are left alone.
- Existing images are not immediately deleted during migration. Existing valid
  bindings are marked in use; existing unused images start retention at migration.
- The current `notify()` already excludes self-notifications. The existing Week 2
  test remains and checks self-comments/self-likes leave the inbox/count empty.

The 24-hour setting is a configurable technical default for this test deployment;
it does not approve the team's broader D06 account/content-retention proposals.
After retention and collection the unused file is permanently removed. It cannot
be recovered by this app. Keep backups when required.

## Apply and verify (macOS, project root)

Use the separate `transcendence-ci-fix` worktree from the preceding CI fix, whose
working tree should be clean and whose HEAD contains `045516d`:

```bash
git status --short
git fetch origin
git merge --ff-only origin/feat/media-storage
git apply --check ~/Downloads/transcendence-media-hardening.patch &&
git apply ~/Downloads/transcendence-media-hardening.patch
make up && make migrate && make test && make web-test
```

If the shared local database already has the account-security migration
`b702e9f1a043`, use a separate review database for this media-only branch. Keep
the original database and credentials intact; do not downgrade/reset it to run
this branch. Combine the two code branches and merge their migrations later.

This increment adds migration `c813a0d4f672`. Restart the API after applying and
migrating. The browser's upload error display already renders backend messages.

Optional explicit collection, including when the API is stopped:

```bash
PYTHONPATH=packages/server .venv/bin/python -m app.media_lifecycle
```

It reports aggregate deleted/retry counts, never file paths or credentials.

Defaults can be overridden in `.env` for `make dev-all`. `compose.app.yml` forwards
all nine new settings. If using the earlier separate `compose.public.yml`, add the
same environment mapping to its API service for custom overrides; code defaults
apply even without those mappings. Settings are named `MEDIA_USER_MAX_BYTES`,
`MEDIA_USER_MAX_FILES`, `MEDIA_TOTAL_MAX_BYTES`, `MEDIA_UPLOAD_ATTEMPTS`,
`MEDIA_RATE_SECONDS`, `MEDIA_MIN_FREE_BYTES`, `MEDIA_UNUSED_HOURS`,
`MEDIA_CLEANUP_SECONDS`, `MEDIA_CLEANUP_BATCH`.

## Account-security branch integration

The account-security patch is separate and has migration `b702e9f1a043`, also based
on `a612d7e8f901`. This media increment must be reviewed on the media PR first.
When both changes are combined later, keep BOTH revision files and create a merge
revision (do not reset the database or rewrite a revision already applied):

```bash
cd packages/server
../../.venv/bin/python -m alembic heads
# Only after both branches are present, if these are the two heads:
../../.venv/bin/python -m alembic merge -m "merge media hardening and account security" c813a0d4f672 b702e9f1a043
../../.venv/bin/python -m alembic upgrade head
../../.venv/bin/python -m alembic check
```

Commit the generated merge revision with that integration, and run all checks.

## PR ownership and ordering

This increment does not remove chat code from #32, merge #31, or resolve the scope
of #29. Coordinate #31's merge first, then update #32 against the resulting master
and review only its remaining media/profile/social differences. #29 also contains
overlapping profile/image/comment/like changes: reconcile them deliberately,
keeping the shared media store rather than adding a second upload implementation.
Do not silently close a teammate's PR or force-push shared branch history.
