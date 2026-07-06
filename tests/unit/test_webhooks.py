"""G5 webhook resumption tests (no network, no API keys; in-process fake verifier)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from reelforge.control.job import Job, JobState
from reelforge.control.webhooks import WebhookFacilitator, receive, sweep


class _FakeOrch:
    """Captures resume() calls so we can assert park/resume wiring without a real loop."""
    def __init__(self, job_store):
        self.job_store = job_store
        self.resumed: list[str] = []
        self.tenant_id = "self"

    def process(self, job):
        self.resumed.append(job.external_requests[-1].request_id)
        return job


def _store_with(job):
    class _Store:
        def __init__(self, j): self.jobs = {j.job_id: j}
        def list(self, tenant):  # noqa: A002
            return list(self.jobs.values())
        def upsert(self, j): self.jobs[j.job_id] = j
    return _Store(job)


def test_park_marks_pending_and_records_request():
    from reelforge.control.job import Job, JobState
    job = Job(job_id="job_xyz")
    fac = WebhookFacilitator(_FakeOrch(_store_with(job)))
    fac.park(job, step="avatar", provider="fal", request_id="req_1")
    assert job.state == JobState.PENDING_EXTERNAL
    assert job.external_requests[0].request_id == "req_1"
    assert job.step_cursor.current_step == "avatar"


def test_receive_verifies_then_resumes():
    from reelforge.control.job import Job, JobState
    job = Job(job_id="job_xyz")
    fac = WebhookFacilitator(_FakeOrch(_store_with(job)))
    fac.park(job, step="avatar", provider="fal", request_id="req_1")

    good_sig = lambda h, b: True  # noqa: E731
    res = receive("fal", {"x-reelforge-step": "avatar"}, b'{"request_id":"req_1"}',
                  register={"fal": good_sig}, facilitator=fac)
    assert res["ok"] and res["status"] == 200 and res["request_id"] == "req_1"
    assert fac.orch.resumed == ["req_1"]


def test_receive_rejects_bad_signature():
    from reelforge.control.job import Job
    job = Job(job_id="job_xyz")
    fac = WebhookFacilitator(_FakeOrch(_store_with(job)))
    fac.park(job, step="avatar", provider="fal", request_id="req_1")
    bad = lambda h, b: False  # noqa: E731
    res = receive("fal", {"x-reelforge-step": "avatar"}, b'{"request_id":"req_1"}',
                  register={"fal": bad}, facilitator=fac)
    assert res["ok"] is False and res["status"] == 401


def test_receive_unknown_provider_404():
    fac = WebhookFacilitator(_FakeOrch(_store_with(Job(job_id="j"))))
    res = receive("ghost", {}, b'{}', register={}, facilitator=fac)
    assert res["ok"] is False and res["status"] == 404


def test_receive_missing_request_id_400():
    fac = WebhookFacilitator(_FakeOrch(_store_with(Job(job_id="j"))))
    res = receive("fal", {"x-reelforge-step": "avatar"}, b'{"nope":1}',
                  register={"fal": lambda h, b: True}, facilitator=fac)
    assert res["ok"] is False and res["status"] == 400


def test_receive_missing_step_header_400():
    fac = WebhookFacilitator(_FakeOrch(_store_with(Job(job_id="j"))))
    res = receive("fal", {}, b'{"request_id":"r"}',
                  register={"fal": lambda h, b: True}, facilitator=fac)
    assert res["ok"] is False and res["status"] == 400


def test_sweep_re_arms_overdue():
    from reelforge.control.job import Job, JobState
    job = Job(job_id="job_old")
    fac = WebhookFacilitator(_FakeOrch(_store_with(job)))
    fac.park(job, step="avatar", provider="fal", request_id="req_old")
    job.external_requests[-1].submitted_at = datetime.now(timezone.utc) - timedelta(minutes=30)
    fac.orch.job_store.upsert(job)
    armed = sweep(fac)
    assert armed == ["req_old"]


def test_sweep_skips_fresh():
    from reelforge.control.job import Job
    job = Job(job_id="job_fresh")
    fac = WebhookFacilitator(_FakeOrch(_store_with(job)))
    fac.park(job, step="avatar", provider="fal", request_id="req_fresh")
    assert sweep(fac) == []
