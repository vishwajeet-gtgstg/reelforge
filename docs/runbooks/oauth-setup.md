# Runbook: YouTube + Instagram OAuth setup (Phase 5)

Goal: give ReelForge real, refreshable tokens for publishing.

## YouTube (Google OAuth2) — ✅ implemented (Phase 5.1)
1. Google Cloud Console → create a project → enable **YouTube Data API v3** + **YouTube Analytics API**.
2. OAuth consent screen (External); scopes `youtube.upload`, `youtube.readonly`, `yt-analytics.readonly`.
3. Create an **OAuth 2.0 Client ID (Desktop)** → download `client_secret.json`.
4. Set `.env`: `REELFORGE__YOUTUBE__CLIENT_ID` + `REELFORGE__YOUTUBE__CLIENT_SECRET` (so tokens can refresh).
5. Connect:
   ```
   uv run reelforge auth youtube --client-secrets /path/to/client_secret.json
   ```
   Opens a browser, stores an **encrypted** token, flips the YouTube `PlatformConnection` to ACTIVE.
6. Publish for real:
   ```
   REELFORGE_PROFILE=local uv run reelforge job create --source <video>  # dry_run=false in local? no—
   ```
   Note: `local` profile still sets `safety.dry_run=true` (dry-run *publishing*). To actually post,
   set `REELFORGE__SAFETY__DRY_RUN=false` and pass `--auto-publish` (the safety gate + HITL still apply).
Quota: default ~10k units/day/project (`videos.insert` ≈1600); request an extension for volume.

## Instagram (Meta)
Requires a **Business/Creator IG account + a Facebook Page**. See [app-review.md](app-review.md)
— IG publishing needs Meta App Review (weeks). Until approved, IG auto-runs DryRun.
