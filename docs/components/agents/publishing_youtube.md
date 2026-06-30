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

## Status: ✅ implemented (Phase 5.1)
`reelforge publish/youtube.py` does a real resumable `videos.insert` (snippet+status;
chapters in description via `build_description`; `publishAt` for scheduling),
`thumbnails.set` (with the Shorts-bug workaround noted), and quota tracking. Credential-gated:
raises a clear `NonRetriableError` until `reelforge auth youtube --client-secrets ...`
activates the connection. Live API path is canonical but **unverified against the live API**
(no creds in CI) — the mocked test proves the request shape + quota; verify end-to-end once
you add your OAuth client.

## Edge cases

## Edge Cases
1. 1:1 also counts as Short → enforce strict 9:16 in `validate()` for determinism.
2. Resumable upload interrupted → resume from byte range; idempotent create keyed by sha256+title.
3. Scheduling tz drift → store UTC `publishAt`, render in channel tz (DST-aware).
4. Double-post on retry → idempotency key per (reel,platform).

## Build / Acceptance
Phase 0: DryRunPublisher writes the payload + runs validation. Real upload = Phase 5.
