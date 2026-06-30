# Runbook: Meta App Review (Instagram publishing) — Phase 5

Instagram Content Publishing requires App Review. **Lead time: weeks.** Until approved,
ReelForge auto-falls-back to DryRunPublisher for IG (never hard-fails).

1. Convert the IG account to **Business/Creator** and link a **Facebook Page**.
2. Meta for Developers → create an App → add the **Instagram Graph API** product.
3. Request Advanced Access for `instagram_content_publish` (and `pages_read_engagement`,
   `pages_show_list`). Submit screencasts showing the use case.
4. After approval, set the IG `PlatformConnection.app_review_state = "approved"` (via
   `reelforge auth instagram`, Phase 5). The selector will then route to the real
   InstagramPublisher.

Hard rules enforced by `validate()` regardless of review state: Reels ≤90s, 9:16,
min width 320, **public downloadable `video_url`**, no caption links (link-in-bio),
Reels can't be carousel items, 100 posts/24h.
