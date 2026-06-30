---
id: publishing-youtube
kind: agent
status: done
phase: 0
depends_on: [publishing]
config_keys: [REELFORGE__YOUTUBE__CLIENT_ID]
contract: {input: PublishRequest, output: PublishResult}
acceptance_tests: [tests/unit/test_publish.py, tests/integration/test_pipeline.py]
---

# Publishing (YouTube)

## Purpose
Upload to YouTube (Shorts are auto-detected at 9:16 + ≤180s), schedule, set chapters.
`validate()` enforces the REAL rules now; `publish()` is Phase 5 (resumable `videos.insert`).

## Phase 5 work
- Resumable `videos.insert` (snippet+status); `privacyStatus`/`publishAt` (UTC).
- Chapters = ≥3 timestamps in description, **first at 00:00** → `templating.build_description`.
- **thumbnails.set bug:** returns 200 but doesn't update Shorts thumbnails → set the
  chosen thumbnail as the video cover frame + upload a JPG fallback.
- Quota tracking: `videos.insert` ≈1600 units + a hidden uploads/day cap →
  `PlatformConnection.quota_used_today`; abort + "request extension" runbook on exhaustion.
- **End screens/cards: NOT in the API** → manual post-publish checklist; never block.

## Edge Cases
1. 1:1 also counts as Short → enforce strict 9:16 in `validate()` for determinism.
2. Resumable upload interrupted → resume from byte range; idempotent create keyed by sha256+title.
3. Scheduling tz drift → store UTC `publishAt`, render in channel tz (DST-aware).
4. Double-post on retry → idempotency key per (reel,platform).

## Build / Acceptance
Phase 0: DryRunPublisher writes the payload + runs validation. Real upload = Phase 5.
