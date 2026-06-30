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

## Phase 5 flow
1. `POST /{ig-user-id}/media` (`media_type=REELS`, **public HTTPS** `video_url`, `caption`,
   `cover_url`, `share_to_feed=true`) → `creation_id`.
2. `POST /{ig-user-id}/media_publish?creation_id=` → published.
Requires Business/Creator account + FB Page + Meta App Review (`instagram_content_publish`).
Until `app_review_state=approved`, the selector auto-falls-back to DryRunPublisher.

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
