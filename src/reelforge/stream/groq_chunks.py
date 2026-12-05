"""Chunked transcription for long VODs via the configured ASR provider (groq_whisper).

Groq caps request bodies (~25 MB free tier) and whisper itself degrades past ~30 min,
so we segment the audio and offset-correct every segment/word by the chunk start.
"""

from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path

from reelforge.core.logging import get_logger
from reelforge.core.types import TranscriptSegment

log = get_logger("reelforge.stream.chunks")


def _load_dotenv() -> None:
    """Same pattern as scripts/movie_recap_demo.py — .env values, never overwrite real env."""
    env_path = Path(__file__).resolve().parents[3] / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text(errors="replace").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k, v)


def _make_ctx():
    import time

    from reelforge.agents.base import StepContext
    from reelforge.control.orchestrator import Orchestrator
    from reelforge.data.store import get_asset_store
    from reelforge.providers.registry import get_registry
    from reelforge.tenant.bootstrap import bootstrap_self_account
    from reelforge.tenant.store import get_tenant_store

    bootstrap_self_account(get_tenant_store())
    orch = Orchestrator()
    return StepContext(
        registry=get_registry(orch.settings),
        assets=get_asset_store(),
        settings=orch.settings,
        tenant_id="self",
        job_id=f"stream_{time.time_ns()}",
        tenant_store=orch.tenant_store,
    )


def transcribe_in_chunks(audio: Path, chunk_min: int = 30) -> list[TranscriptSegment]:
    """Segment audio into chunk_min-minute pieces, transcribe each via the registry ASR
    provider (groq whisper-large-v3 in local profile), merge with corrected timestamps."""
    _load_dotenv()
    ctx = _make_ctx()
    from reelforge.providers.base import Capability

    asr = ctx.registry.get(Capability.ASR)
    tmpdir = Path(tempfile.mkdtemp(prefix="rf_chunks_"))
    seg_sec = chunk_min * 60
    p = subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(audio),
         "-f", "segment", "-segment_time", str(seg_sec), "-c", "copy",
         str(tmpdir / "chunk_%04d.mp3")],
        capture_output=True, text=True, timeout=1800,
    )
    if p.returncode != 0:
        raise RuntimeError(f"audio segmentation failed: {p.stderr[-300:]}")
    chunks = sorted(tmpdir.glob("chunk_*.mp3"))
    if not chunks:
        raise RuntimeError("no audio chunks produced")

    merged: list[TranscriptSegment] = []
    for i, chunk in enumerate(chunks):
        ref = ctx.assets.put(str(chunk), tenant_id="self", kind="audio",
                             mime="audio/mpeg", original_name=chunk.name)
        t = asr.transcribe(ref)
        offset_ms = i * seg_sec * 1000
        for j, seg in enumerate(t.segments):
            merged.append(TranscriptSegment(
                seg_id=f"c{i}_s{j}",
                start_ms=seg.start_ms + offset_ms,
                end_ms=seg.end_ms + offset_ms,
                text=seg.text,
                speaker=seg.speaker,
                words=[w.__class__(start_ms=w.start_ms + offset_ms, end_ms=w.end_ms + offset_ms,
                                   text=w.text) for w in (seg.words or [])],
            ))
        log.info("chunks.transcribed", chunk=i + 1, of=len(chunks), segs=len(t.segments))

    merged.sort(key=lambda s: s.start_ms)
    log.info("chunks.done", chunks=len(chunks), segments=len(merged))
    return merged
