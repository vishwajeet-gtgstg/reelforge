"""G0 acceptance: the generate-from-scratch pipeline runs end-to-end at $0 spend.

DryRun profile => every generation capability (TTS/AVATAR/VIDEO_GEN) is DryRun, so no
hosted API is called. The composition step still emits a REAL 9:16 mp4 (a test-pattern base
+ the script's captions via render_reel) when ffmpeg is present, else a placeholder reel.
"""

from __future__ import annotations

from reelforge.control.job import JobKind, JobState
from reelforge.control.orchestrator import CreateGenerateJobRequest, Orchestrator
from reelforge.tenant.bootstrap import bootstrap_self_account
from reelforge.tenant.store import get_tenant_store


def test_generate_dryrun_completes_zero_spend():
    bootstrap_self_account(get_tenant_store())
    orch = Orchestrator()
    job = orch.create_generate_job(CreateGenerateJobRequest(niche="personal finance", language="en"))
    job = orch.process(job)

    assert job.kind == JobKind.GENERATE
    assert job.state == JobState.COMPLETED, f"state={job.state}, error={job.error}"
    assert job.reels, "no reel generated"
    assert job.script and job.script["hook"], "script not written"
    # Zero spend (DryRun providers never debit).
    assert job.cost_accrued.usd_estimate == 0.0
    # Dry-run published to both platforms.
    assert job.publish_state and all(p.status == "dryrun" for p in job.publish_state)

    # The reel is a real 9:16 mp4 when ffmpeg is present (test-pattern + captions).
    from reelforge.data.media import have_ffmpeg, probe_dimensions
    from reelforge.data.store import get_asset_store
    if have_ffmpeg():
        path = get_asset_store().get_local(job.reels[0].asset_id, "self")
        if path.stat().st_size > 5_000:  # not the placeholder
            w, h = probe_dimensions(path)
            assert (w, h) == (1080, 1920)
