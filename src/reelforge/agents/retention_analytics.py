"""Retention analytics agent: pull the YouTube retention curve and align it to the transcript.

Phase 6.2: when a YouTube OAuth token is available (and not dryrun), fetches the REAL curve
via the YT Analytics API (publish/retention_youtube.py). Otherwise uses a synthetic snapshot
so the learning loop is exercisable without OAuth. Either way, spike/drop buckets are aligned
to transcript moments so channel_profile can learn from them.
"""

from __future__ import annotations

from reelforge.agents.base import Agent, StepContext
from reelforge.providers.dryrun import dryrun_retention_snapshot


class RetentionAnalyticsAgent(Agent):
    """Fetch + align the retention curve to transcript moments."""

    name = "retention_analytics"
    skills = [{"id": "ingest-retention", "name": "Ingest Retention", "description": "Pull & align YouTube retention curve."}]

    def run(self, ctx: StepContext, *, video_id: str, channel_id: str, transcript=None):
        snap = self._fetch_real(ctx, video_id) or dryrun_retention_snapshot(
            video_id=video_id, channel_id=channel_id
        )
        if transcript and transcript.segments:
            total = max((s.end_ms for s in transcript.segments), default=1)
            moments = []
            for elapsed, watch in snap.spikes:
                ms = int(elapsed * total)
                seg = next((s for s in transcript.segments if s.start_ms <= ms <= s.end_ms), None)
                moments.append({
                    "elapsed_ratio": elapsed, "watch_ratio": watch, "at_ms": ms,
                    "text": (seg.text[:80] if seg else ""),
                    "kind": "spike" if watch > 0.6 else "drop",
                })
            snap.aligned_moments = moments
        return snap

    def _fetch_real(self, ctx: StepContext, video_id: str):
        if getattr(ctx.settings.providers, "dryrun_all", False):
            return None
        store = getattr(ctx, "tenant_store", None)
        if store is None:
            return None
        from reelforge.publish.oauth import credentials_from_token
        from reelforge.publish.retention_youtube import fetch_retention
        from reelforge.tenant.models import ConnStatus

        conn = next((c for c in store.list_connections(ctx.tenant_id)
                     if c.platform == "youtube" and c.status == ConnStatus.ACTIVE), None)
        if not conn:
            return None
        token = store.get_token(conn.oauth_token_id)
        if not token or not token.access_token_enc:
            return None
        try:
            creds = credentials_from_token(token, ctx.settings, ctx.tenant_id)
            return fetch_retention(creds, video_id)
        except Exception:  # noqa: BLE001  (no/failed creds -> synthetic)
            return None
