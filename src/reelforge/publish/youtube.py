"""YouTube publisher — REAL upload lands in Phase 5.

validate() (the hard rules) is real NOW so problems surface early. publish() is
gated: until Phase 5 wires OAuth + the resumable `videos.insert` flow, it raises
a clear error. The orchestrator only reaches publish() here when dry_run=false
AND the channel's PlatformConnection is ACTIVE with a valid token.

Phase 5 work (see docs/components/agents/publishing_youtube.md):
  - resumable videos.insert (snippet+status), privacyStatus / publishAt (UTC)
  - chapters in description (>=3 timestamps, first 00:00) -> templating.build_description
  - thumbnails.set bug workaround: set cover frame + JPG fallback (Shorts)
  - quota tracking via PlatformConnection.quota_used_today (~1600 units/insert)
  - end screens / cards: NOT available via API -> manual checklist, never block
"""

from __future__ import annotations

from reelforge.core.errors import NonRetriableError
from reelforge.core.types import PublishRequest, PublishResult
from reelforge.publish.base import Publisher, PublisherError, ValidationIssue
from reelforge.publish.rules import validate_youtube


class YouTubePublisher:
    platform = "youtube"

    def can_handle(self, post: PublishRequest) -> bool:
        return post.platform == "youtube"

    def validate(self, post: PublishRequest) -> list[ValidationIssue]:
        return validate_youtube(post)

    def publish(self, post: PublishRequest, *, tenant_id: str) -> PublishResult:
        # Phase 5: implement resumable videos.insert here. Until then, refuse.
        raise NonRetriableError(
            "YouTube real publish is Phase 5 work. Run with --dry-run, or wire OAuth "
            "(docs/runbooks/oauth-setup.md) and implement publishing_youtube.publish()."
        )

    def status(self, external_id: str, *, tenant_id: str) -> str:
        raise PublisherError("Phase 5")

    def delete(self, external_id: str, *, tenant_id: str) -> None:
        raise PublisherError("Phase 5")
