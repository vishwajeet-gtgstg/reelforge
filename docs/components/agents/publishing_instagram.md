---
id: publishing-instagram
kind: agent
status: done
phase: 0
depends_on: [publishing, data_plane]
config_keys: [REELFORGE__INSTAGRAM__APP_ID]
contract: {input: PublishRequest, output: PublishResult}
acceptance_tests: [tests/unit/test_publish.py, tests/integration/test_pipeline.py]
---

# Publishing (Instagram)

## Purpose
2-step Reels publish. `validate()` enforces REAL rules now; `publish()` is Phase 5.

## Status: ✅ implemented (Phase 5.2)
`reelforge publish/instagram.py` does the real 2-step publish (container → media_publish)
via the Meta Graph API (v21.0), with caption templating (link-in-bio), cover image, and
quota tracking. App-Review-gated: the selector only routes here when the connection is
ACTIVE **and** `app_review_state="approved"`; otherwise DryRunPublisher. Live path is
canonical but **unverified against the live API** (no Meta creds in CI) — mocked test
covers the 2-step request shape + quota.

## Auth
```
reelforge auth instagram --token <page_access_token> --ig-user-id <id> --approved
```
(Page token + ig-user-id from the Meta Graph API Explorer; `--approved` asserts App Review
is complete. Without it, IG stays on DryRun.)

## Hard rules (validate, real now)

## Hard rules (validate, real now)
≤90s · 9:16 · min width 320 · **public downloadable URL** (no `asset://`) · **no caption
links** (link-in-bio) · Reels can't be carousel items · 100 posts/24h.

## Edge Cases
1. Internal `asset://` uri → AssetStore `signed_url(public=True)` behind cloudflared (dev) / S3 presigned (prod); preflight HEAD.
2. >90s → auto-trim if possible else reject (validate).
3. Caption >2200 or >30 hashtags → truncate/flag.
4. App Review pending (weeks) → DryRunPublisher fallback; never hard-fail.

## Build / Acceptance
Phase 0: DryRunPublisher. Real publish = Phase 5 (after runbooks/app-review.md).
