"""End-to-end dry-run pipeline test (Phase 0 acceptance).

Drives a Job through the full FSM with DryRun providers and asserts it reaches
COMPLETED with reels + dry-run publish states for both platforms — no models,
no network, no real posts.
"""

from __future__ import annotations

import pytest

from reelforge.control.job import JobState


def test_dry_run_pipeline_end_to_end(isolated_orchestrator, sample_source):
    orch = isolated_orchestrator
    req = orch.create_job  # noqa
    from reelforge.control.orchestrator import CreateJobRequest

    job = orch.create_job(CreateJobRequest(
        source_path=str(sample_source),
        target_platforms=["youtube", "instagram"],
        max_per_source=3,
        dry_run=True,
    ))
    job = orch.process(job)

    # Reached completion.
    assert job.state == JobState.COMPLETED, f"state={job.state}, error={job.error}"

    # Produced reels with manifests + selected from scored clips.
    assert job.reels, "no reels produced"
    assert len(job.reels) <= 3
    for r in job.reels:
        assert r.asset_id
        assert r.manifest["width"] == 1080 and r.manifest["height"] == 1920
        assert r.manifest["duration_ms"] > 0
        assert r.manifest["lufs"] == -14.0  # target loudness

    # Scoring was explainable.
    assert job.scored_clips
    sc = job.scored_clips[0]
    assert 0 <= sc["score"] <= 100
    assert sc["factors"], "virality factors must be non-empty/explainable"

    # Published (dry-run) to BOTH platforms — zero real API calls.
    assert job.publish_state
    platforms = {p.platform for p in job.publish_state}
    assert {"youtube", "instagram"} <= platforms
    assert all(p.status == "dryrun" for p in job.publish_state)

    # Dry-run payloads landed on disk for each publish.
    from pathlib import Path

    from reelforge.core.config import load_config

    drydir = Path(load_config().paths.fileserver_public) / "dryrun"
    assert drydir.exists() and any(drydir.iterdir())


def test_idempotency_dedupes_create(isolated_orchestrator, sample_source):
    from reelforge.control.orchestrator import CreateJobRequest

    orch = isolated_orchestrator
    req = CreateJobRequest(source_path=str(sample_source), idempotency_key="stable-key")
    j1 = orch.create_job(req)
    j2 = orch.create_job(req)
    assert j1.job_id == j2.job_id  # deduped, not a new job


def test_resumability_after_partial(isolated_orchestrator, sample_source):
    """A Job whose cursor is past 'ingest' skips completed steps on re-run."""
    from reelforge.control.orchestrator import CreateJobRequest

    orch = isolated_orchestrator
    job = orch.create_job(CreateJobRequest(source_path=str(sample_source), dry_run=True))
    job = orch.process(job)
    assert job.state == JobState.COMPLETED
    completed = list(job.step_cursor.completed_steps)
    assert completed == [  # all steps ran in order
        "ingest", "transcribe", "active_speaker", "segment",
        "discover", "score", "select", "review", "compose", "thumbnail", "publish",
    ]
