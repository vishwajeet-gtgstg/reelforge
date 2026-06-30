# Subsystem: Safety / Policy Gating

**Goal:** never post by accident, never get the account flagged/banned, never ship
restricted-licensed output. Enforced via config + the `review_gateway`.

- **Dry-run default:** `REELFORGE__SAFETY__DRY_RUN=true` until explicitly opted out.
  `auto_publish` requires a per-Job flag **and** a green safety gate.
- **Double-post prevention:** idempotency key per (reel,platform); dedupe on `external_id`.
- **Automation cadence:** per-channel caps (max posts/day, min gap, duplicate-window,
  content-variety score) to avoid behavior flags. (Phase 5)
- **Copyright / Content ID:** acoustic-fingerprint scan (chromaprint/ACRcloud) before
  publish; block or strip trending copyrighted audio. (Phase 5)
- **Banned/flag text:** regex + LLM classifier on caption/hook/CTA. (Phase 5)
- **Generated-content disclosure:** auto-set platform labels (YT "altered content"). (Phase 5)
- **HITL:** `review_gateway` parks the Job in `INPUT_REQUIRED` before any real publish.
- **Partial failure:** resume from `step_cursor`; never re-publish completed reels.

## Phase 5.3: SafetyGate (implemented)
`publish/safety.py` runs before every REAL publish (dry-run bypasses). Backed by a `posts`
ledger (`tenant/store.py`). Blocks (status="skipped", batch continues) on:
  - duplicate reel (same sha256 to same platform within `duplicate_window_hours`)
  - cadence cap (`cadence_max_per_day` per channel+platform per UTC day)
  - min-gap (`cadence_min_gap_minutes` since last post)
  - banned text (`banned_patterns` substring match in caption/hook/CTA)
Successful real posts are recorded (`record_post`) to drive future checks. Config under
`[safety]` in TOML. Tests: `tests/unit/test_safety.py` (6).
