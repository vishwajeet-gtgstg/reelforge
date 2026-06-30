"""Publisher selection: pick the right adapter per (platform, dry_run, connection).

Selection rules:
  - safety.dry_run == true  -> DryRunPublisher (for ANY platform)   [Phase 0 default]
  - youtube                  -> YouTubePublisher (Phase 5 real)
  - instagram                -> InstagramPublisher only if the connection's
                                app_review_state == "approved"; otherwise DryRunPublisher
                                (App Review has weeks of lead time — never hard-fail).
"""

from __future__ import annotations

from reelforge.core.config import Settings
from reelforge.core.types import PublishRequest
from reelforge.publish.base import Publisher
from reelforge.publish.dryrun import DryRunPublisher
from reelforge.publish.instagram import InstagramPublisher
from reelforge.publish.youtube import YouTubePublisher


def select_publisher(
    post: PublishRequest,
    *,
    settings: Settings,
    app_review_state: str = "not_required",
) -> Publisher:
    if settings.safety.dry_run:
        return DryRunPublisher(settings)

    if post.platform == "youtube":
        return YouTubePublisher()
    if post.platform == "instagram":
        if app_review_state == "approved":
            return InstagramPublisher()
        return DryRunPublisher(settings)  # not reviewed yet -> safe fallback
    return DryRunPublisher(settings)
