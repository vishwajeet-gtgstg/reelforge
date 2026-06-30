"""Instagram publisher — REAL 2-step Reels publish lands in Phase 5.

Phase 5 flow (docs/components/agents/publishing_instagram.md):
  1. POST /{ig-user-id}/media  (media_type=REELS, PUBLIC https video_url, caption,
     cover_url, share_to_feed=true) -> creation_id
  2. POST /{ig-user-id}/media_publish?creation_id=... -> published
Requires Business/Creator account + FB Page + Meta App Review for
`instagram_content_publish` (weeks of lead time). Until app_review_state=approved,
the selector falls back to DryRunPublisher automatically.

Hard rules (validate, real now): <=90s, 9:16, min width 320, PUBLIC downloadable
URL (no asset://), no clickable caption links (link-in-bio), Reels can't be
carousel items, 100 posts/24h.
"""

from __future__ import annotations

from reelforge.core.errors import NonRetriableError
from reelforge.core.types import PublishRequest, PublishResult
from reelforge.publish.base import Publisher, PublisherError, ValidationIssue
from reelforge.publish.rules import validate_instagram


class InstagramPublisher:
    platform = "instagram"

    def can_handle(self, post: PublishRequest) -> bool:
        return post.platform == "instagram"

    def validate(self, post: PublishRequest) -> list[ValidationIssue]:
        return validate_instagram(post)

    def publish(self, post: PublishRequest, *, tenant_id: str) -> PublishResult:
        raise NonRetriableError(
            "Instagram real publish is Phase 5 work and requires Meta App Review. "
            "Run with --dry-run, or complete runbooks/app-review.md + oauth-setup.md."
        )

    def status(self, external_id: str, *, tenant_id: str) -> str:
        raise PublisherError("Phase 5")

    def delete(self, external_id: str, *, tenant_id: str) -> None:
        raise PublisherError("Phase 5")
