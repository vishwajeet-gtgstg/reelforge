"""Retention feedback-loop test (Phase 6): publish -> learn -> profile persists + biases
the next clip discovery. Uses the synthetic retention snapshot (no OAuth needed)."""

from __future__ import annotations

from reelforge.control.job import JobState
from reelforge.control.orchestrator import CreateJobRequest


def test_retention_loop_persists_and_biases(isolated_orchestrator, sample_source):
    orch = isolated_orchestrator
    # 1) Run a job to completion (dry-run providers -> fast; produces transcript + dry-run publish).
    job1 = orch.process(orch.create_job(CreateJobRequest(source_path=str(sample_source), dry_run=True)))
    assert job1.state == JobState.COMPLETED

    # 2) Learn from retention (synthetic snapshot).
    profile = orch.run_retention_learning(job1.job_id)
    assert profile.version == 2  # default v1 -> +1
    # Synthetic curve: early watch_ratio 0.92 (>=0.7), tail 0.43 (<0.5) -> "else" branch.
    assert profile.target_durations_ms == [20000, 35000, 45000]

    # 3) Persisted to the store.
    from reelforge.tenant.store import get_tenant_store

    persisted = get_tenant_store().get_profile(job1.channel_id)
    assert persisted is not None and persisted.version == 2

    # 4) The NEXT job's clip discovery reads the learned profile (loop closes).
    job2 = orch.process(orch.create_job(CreateJobRequest(source_path=str(sample_source), dry_run=True)))
    assert job2.channel_profile["version"] == 2
    assert job2.channel_profile["target_durations_ms"] == [20000, 35000, 45000]
