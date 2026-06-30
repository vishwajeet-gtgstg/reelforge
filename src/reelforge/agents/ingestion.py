"""Ingestion agent: download/validate/normalize the source, fingerprint it.

Phase 0 (dry-run): content-address the source into the asset store, probe duration
& dimensions via ffprobe if available (no re-encode), and derive an audio asset
(placeholder). Phase 1 normalizes to a CFR H.264/AAC master and extracts real audio.
"""

from __future__ import annotations

from pathlib import Path

from reelforge.agents.base import Agent, StepContext
from reelforge.data.media import probe_dimensions, probe_duration_ms


class IngestionAgent(Agent):
    """Download/validate/normalize source video; extract audio; fingerprint."""

    name = "ingestion"
    skills = [{"id": "ingest-video", "name": "Ingest Video", "description": "Normalize and fingerprint a source video."}]

    def run(self, ctx: StepContext, source_path: Path | str) -> tuple[object, object]:
        path = Path(source_path)
        dur = probe_duration_ms(path) or 60_000
        w, h = probe_dimensions(path)
        # In dry-run the "normalized" asset IS the source (content-addressed).
        normalized = ctx.assets.put(
            path, tenant_id=ctx.tenant_id, kind="video", mime="video/mp4",
            original_name=path.name, duration_ms=dur, width=w, height=h,
        )
        audio = ctx.assets.put_bytes(
            b"dryrun-audio", tenant_id=ctx.tenant_id, kind="audio", mime="audio/wav",
            original_name="audio.wav",
        )
        return normalized, audio
