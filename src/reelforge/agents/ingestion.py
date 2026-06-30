"""Ingestion agent: download/validate/normalize the source, fingerprint it.

Extracts REAL audio (16kHz mono WAV via ffmpeg) so downstream ASR / audio-events
providers have genuine audio — not a placeholder. Phase 0 dry-run still works because
ffmpeg extraction is cheap and not a "model". If ffmpeg is absent, falls back to a
placeholder so the pipeline never hard-fails.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

from reelforge.agents.base import Agent, StepContext
from reelforge.core.logging import get_logger
from reelforge.data.media import probe_dimensions, probe_duration_ms

log = get_logger("reelforge.agents.ingestion")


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
        audio = self._extract_audio(ctx, normalized)
        return normalized, audio

    def _extract_audio(self, ctx: StepContext, normalized) -> object:
        if not shutil.which("ffmpeg"):
            log.warning("ingest.ffmpeg_missing", hint="audio is a placeholder; ASR will be DryRun-only")
            return ctx.assets.put_bytes(
                b"dryrun-audio", tenant_id=ctx.tenant_id, kind="audio", mime="audio/wav",
                original_name="audio.wav",
            )
        src = ctx.assets.get_local(normalized.asset_id, ctx.tenant_id)
        tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
        tmp.close()
        try:
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error", "-i", str(src),
                 "-ac", "1", "-ar", "16000", tmp.name],
                check=True, timeout=180,
            )
            return ctx.assets.put(
                tmp.name, tenant_id=ctx.tenant_id, kind="audio", mime="audio/wav",
                original_name="audio.wav", move=True,
            )
        except Exception as e:  # noqa: BLE001  (source has no audio stream, etc.)
            log.warning("ingest.audio_extract_failed", error=str(e), hint="using placeholder audio")
            return ctx.assets.put_bytes(
                b"dryrun-audio", tenant_id=ctx.tenant_id, kind="audio", mime="audio/wav",
                original_name="audio.wav",
            )
