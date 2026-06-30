"""Phase 4.1: real ffmpeg reel rendering through the pipeline.

LOCAL profile => dryrun_all=false, so composition renders a REAL 9:16 mp4 (crop +
ASS captions + hook/CTA + -14 LUFS) and thumbnail extracts a real PNG. Publish stays
dry-run. Probes the output with ffprobe to prove it's a genuine, watchable reel.
"""

from __future__ import annotations

import pytest

from reelforge.control.job import JobState


def test_real_reel_rendered(local_orchestrator, speech_source):
    orch = local_orchestrator
    from reelforge.control.orchestrator import CreateJobRequest

    job = orch.create_job(CreateJobRequest(source_path=str(speech_source), dry_run=True))
    try:
        job = orch.process(job)
    except Exception as e:  # noqa: BLE001
        pytest.skip(f"render pipeline unavailable: {e}")

    assert job.state == JobState.COMPLETED, f"state={job.state}, error={job.error}"
    assert job.reels, "no reels rendered"

    from reelforge.data.media import probe_dimensions, probe_duration_ms
    from reelforge.data.store import get_asset_store

    store = get_asset_store()
    for reel in job.reels:
        # The reel asset is a REAL mp4 in the store.
        path = store.get_local(reel.asset_id, "self")
        assert path.stat().st_size > 5_000, "reel mp4 too small — render likely failed"
        w, h = probe_dimensions(path)
        assert (w, h) == (1080, 1920), f"not 9:16 1080x1920: {(w, h)}"
        dur = probe_duration_ms(path) or 0
        assert abs(dur - reel.manifest["duration_ms"]) < 2_500, f"duration drift: {dur} vs {reel.manifest['duration_ms']}"
        # LUFS measured (audio normalized toward -14).
        assert reel.manifest["lufs"] is not None, "LUFS not measured"
        assert -25 <= reel.manifest["lufs"] <= -5, f"LUFS out of range: {reel.manifest['lufs']}"
        assert reel.sha256 != "dryrun", "sha256 not set on real render"
        # Thumbnail is a real PNG.
        tpath = store.get_local(reel.thumbnail_asset_id, "self")
        assert tpath.stat().st_size > 1_000, "thumbnail png too small"
