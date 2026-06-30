# Runbook: YouTube + Instagram OAuth setup (Phase 5)

Goal: give ReelForge real, refreshable tokens for publishing.

## YouTube (Google OAuth2)
1. Google Cloud Console → create a project → enable **YouTube Data API v3** + **YouTube Analytics API**.
2. OAuth consent screen (External); add scopes:
   `youtube.upload`, `youtube.readonly`, `yt-analytics.readonly`.
3. Create OAuth 2.0 Client (Desktop or Web). Put creds in `.env`:
   `REELFORGE__YOUTUBE__CLIENT_ID`, `REELFORGE__YOUTUBE__CLIENT_SECRET`.
4. Run the (Phase 5) `reelforge auth youtube` flow → stores an encrypted token on the
   YouTube `PlatformConnection` (status ACTIVE). Quota default ~10k units/day/project;
   request an extension for volume.

## Instagram (Meta)
Requires a **Business/Creator IG account + a Facebook Page**. See [app-review.md](app-review.md)
— IG publishing needs Meta App Review (weeks). Until approved, IG auto-runs DryRun.
