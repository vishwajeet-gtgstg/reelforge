"""Retention analytics agent: pull the YouTube retention curve and align it to the
transcript (the data that tells us WHERE viewers stay/drop).

Phase 0 uses a synthetic snapshot (dryrun_retention_snapshot) so the feedback loop
runs without YouTube Analytics access. Phase 6 calls the real YouTube Analytics API
(audienceWatchRatio by elapsedVideoTimeRatio; channel-owner OAuth; 24-72h lag,
bucketed granularity). Alignment maps spike/drop buckets to transcript moments.
"""

from __future__ import annotations

from reelforge.agents.base import Agent, StepContext
from reelforge.providers.dryrun import dryrun_retention_snapshot


class RetentionAnalyticsAgent(Agent):
    """Fetch + align the retention curve to transcript moments."""

    name = "retention_analytics"
    skills = [{"id": "ingest-retention", "name": "Ingest Retention", "description": "Pull & align YouTube retention curve."}]

    def run(self, ctx: StepContext, *, video_id: str, channel_id: str, transcript=None):
        snap = dryrun_retention_snapshot(video_id=video_id, channel_id=channel_id)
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
