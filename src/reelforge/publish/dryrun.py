"""DryRunPublisher — validates against REAL platform rules, then writes the
would-be payload to disk. ZERO network/API calls. Selected whenever
safety.dry_run is true (Phase 0 default) or a platform connection is not approved.

This is the only publisher the orchestrator may select when
REELFORGE__SAFETY__DRY_RUN=true (env-guarded invariant).
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from reelforge.core.config import Settings
from reelforge.core.ids import new_id
from reelforge.core.types import PublishRequest, PublishResult
from reelforge.publish.base import Publisher, ValidationIssue
from reelforge.publish.rules import validate_instagram, validate_youtube
from reelforge.publish.templating import build_caption, build_description, chapters_from_manifest


class DryRunPublisher:
    platform = "dryrun"

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings

    def can_handle(self, post: PublishRequest) -> bool:
        return True

    def validate(self, post: PublishRequest) -> list[ValidationIssue]:
        if post.platform == "youtube":
            return validate_youtube(post)
        if post.platform == "instagram":
            return validate_instagram(post)
        return []

    def _payload_dir(self) -> Path:
        from reelforge.core.config import load_config

        s = self.settings or load_config()
        d = Path(s.paths.fileserver_public) / "dryrun"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def publish(self, post: PublishRequest, *, tenant_id: str) -> PublishResult:
        issues = self.validate(post)
        desc = (
            build_description(snippet=post.snippet, hook=post.hook, body=post.body)
            if post.platform == "youtube"
            else build_caption(snippet=post.snippet, hook=post.hook, body=post.body, bio_link=post.bio_link)
        )

        payload = {
            "platform": post.platform,
            "tenant_id": tenant_id,
            "channel_id": post.channel_id,
            "reel_asset_id": post.reel_ref.asset_id,
            "thumb_asset_id": post.thumb_ref.asset_id if post.thumb_ref else None,
            "title": post.snippet.title,
            "tags": post.snippet.tags,
            "privacy": post.privacy,
            "scheduled_at": post.schedule_at.isoformat() if post.schedule_at else None,
            "rendered_text": desc,
            "validation_issues": [i.model_dump() for i in issues],
            "note": "DRY-RUN: no platform API was called.",
            "at": datetime.now(timezone.utc).isoformat(),
        }
        external = new_id("dry")
        (self._payload_dir() / f"{external}.json").write_text(json.dumps(payload, indent=2))

        return PublishResult(
            platform=post.platform,
            external_id=external,
            status="dryrun",
            posted_at=datetime.now(timezone.utc),
            quota_used=0,
            detail=f"{len(issues)} validation note(s); payload written to dryrun/{external}.json",
        )

    def status(self, external_id: str, *, tenant_id: str) -> str:
        return "dryrun"

    def delete(self, external_id: str, *, tenant_id: str) -> None:
        p = self._payload_dir() / f"{external_id}.json"
        if p.exists():
            p.unlink()
