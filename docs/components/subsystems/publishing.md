# Subsystem: Publishing

**Files:** `src/reelforge/publish/` (`base.py`, `rules.py`, `templating.py`,
`dryrun.py`, `youtube.py`, `instagram.py`, `selector.py`)

Common `Publisher` interface: `can_handle / validate / publish / status / delete`.
The orchestrator picks one per (platform, dry_run, connection) via `select_publisher`.

- **DryRunPublisher:** validates against the REAL rules, writes the would-be payload to
  `data/fileserver_public/dryrun/<id>.json`, **zero API calls**. The only publisher
  selectable when `REELFORGE__SAFETY__DRY_RUN=true`.
- **Rules (real now):** YT Shorts = 9:16 + ≤180s; IG Reels = ≤90s, 9:16, ≥320w, PUBLIC
  URL, no caption links; chapters need ≥3 timestamps first at 00:00; length/hashtag caps.
- **Templating (Jinja2):** YT `{hook}\n{body}\nChapters\n00:00…\n{tags}\n{links}` (≤5000);
  IG `{hook}\n{body}\n{hashtags}\n🔗 {bio_link}` (≤2200, front-load first 125).
- **Scheduling:** UTC `publishAt`; render in channel tz (DST-aware).
- **Quota/rate-limit:** per-platform ledger; backoff honors `Retry-After`/`X-RateLimit-Reset`.
- **App Review:** IG `instagram_content_publish` needs review (weeks); until
  `app_review_state=approved`, selector falls back to DryRunPublisher.
- **Real upload = Phase 5** (resumable YT `videos.insert`; IG 2-step container→publish).
