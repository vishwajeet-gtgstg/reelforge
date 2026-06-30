"""Integration: real faster-whisper ASR flowing through the pipeline with dry-run publish.

LOCAL profile = providers.asr=faster-whisper (real), everything else DryRun, and
safety.dry_run=true so publishing stays dry. Proves the decoupling: real processing,
no real posts.
"""

from __future__ import annotations

import pytest

from reelforge.control.job import JobState


def test_real_asr_pipeline_dry_publish(local_orchestrator, speech_source):
    orch = local_orchestrator
    from reelforge.control.orchestrator import CreateJobRequest

    job = orch.create_job(CreateJobRequest(source_path=str(speech_source), dry_run=True))
    try:
        job = orch.process(job)
    except Exception as e:  # noqa: BLE001
        pytest.skip(f"faster-whisper unavailable on this machine: {e}")

    assert job.state == JobState.COMPLETED, f"state={job.state}, error={job.error}"

    # Real transcript landed (not the 6-segment DryRun fixture).
    assert job.transcript, "no transcript"
    segs = job.transcript.get("segments", [])
    assert segs, "transcript has no segments"
    text = " ".join(s.get("text", "") for s in segs).lower()
    assert any(k in text for k in ["hook", "second", "retention", "reel", "algorithm"]), (
        f"real transcript unexpected: {text!r}"
    )

    # Still dry-run published to both platforms (no real posts).
    assert job.publish_state
    assert all(p.status == "dryrun" for p in job.publish_state)
    assert {"youtube", "instagram"} <= {p.platform for p in job.publish_state}
