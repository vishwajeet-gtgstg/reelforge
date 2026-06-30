"""Publishing layer: platform adapters behind a common Publisher interface.

Phase 0 ships the DryRunPublisher (writes payloads to disk, zero API calls) plus
the real platform VALIDATION rules (pure logic). Real YouTube/Instagram upload
lands in Phase 5 behind the same interface (runbooks/oauth-setup.md).
"""

from reelforge.publish.base import Publisher, PublisherError, ValidationIssue
from reelforge.publish.dryrun import DryRunPublisher
from reelforge.publish.instagram import InstagramPublisher
from reelforge.publish.youtube import YouTubePublisher
from reelforge.publish.templating import build_description, build_caption
from reelforge.publish.selector import select_publisher

__all__ = [
    "Publisher",
    "PublisherError",
    "ValidationIssue",
    "DryRunPublisher",
    "YouTubePublisher",
    "InstagramPublisher",
    "build_description",
    "build_caption",
    "select_publisher",
]
