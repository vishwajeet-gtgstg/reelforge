"""Safety gate: the last check before any REAL publish (Phase 5.3).

Protects against the things that get automation accounts flagged/banned:
  - duplicate posts (same reel to the same platform within a window)
  - cadence over-run (too many posts/day)
  - min-gap violation (posts too close together)
  - banned text in caption/hook/CTA

Only runs for real publishing (dry_run bypasses via DryRunPublisher). A blocked post is
recorded as status="skipped" with the reason — never raised hard (the rest of the batch
still ships).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from reelforge.core.config import Settings
from reelforge.core.types import PublishRequest


def _parse(iso: str) -> datetime:
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except ValueError:
        return datetime.now(timezone.utc)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


class SafetyGate:
    def __init__(self, settings: Settings) -> None:
        self.s = settings.safety

    def check(self, post: PublishRequest, store, tenant_id: str) -> tuple[bool, str]:
        now = datetime.now(timezone.utc)
        platform = post.platform
        sha = post.reel_ref.asset_id  # content-addressed == sha256

        # 1) duplicate reel within the window
        dup_since = (now - timedelta(hours=self.s.duplicate_window_hours)).isoformat()
        if store.has_duplicate(tenant_id, platform, sha, dup_since):
            return False, f"duplicate reel within {self.s.duplicate_window_hours}h"

        # 2) cadence cap (per channel+platform per UTC day)
        if store.count_posts_today(tenant_id, platform) >= self.s.cadence_max_per_day:
            return False, f"cadence cap {self.s.cadence_max_per_day}/day reached for {platform}"

        # 3) min gap between posts
        last = store.last_post_at(tenant_id, platform)
        if last and (now - _parse(last)) < timedelta(minutes=self.s.cadence_min_gap_minutes):
            return False, f"min gap {self.s.cadence_min_gap_minutes}m not met since last {platform} post"

        # 4) banned text (substring, case-insensitive) in any user-facing copy
        if self.s.banned_patterns:
            text = " ".join([
                post.hook or "", post.body or "",
                post.snippet.title or "", post.snippet.description or "",
            ]).lower()
            for p in self.s.banned_patterns:
                if p and p.lower() in text:
                    return False, f"banned text: {p!r}"

        return True, "ok"
