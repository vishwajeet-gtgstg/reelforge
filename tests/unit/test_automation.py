"""AutomationLoop unit tests — mocked orchestrator, real isolated TenantStore, dry-run.

Covers the safety/ramp control logic: kill-switch, pause, cadence cap, success recording
+ pipeline rotation, failure escalation, restriction-signal auto-pause, and cadence ramp-up.
No real pipelines, network, or subprocesses are touched.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from reelforge.core.config import load_config
from reelforge.tenant.bootstrap import bootstrap_self_account
from reelforge.tenant.store import get_tenant_store


def _settings(**auto) -> "Settings":  # type: ignore[name-defined]
    s = load_config()
    s.safety.dry_run = True  # never start a tunnel / jitter in unit tests
    for k, v in auto.items():
        setattr(s.automation, k, v)
    return s


class _FakeOrch:
    """Stand-in orchestrator: records creates + returns a synthetic published job."""

    def __init__(self, ts, settings, process_fn=None, raise_exc=None):
        self.tenant_store = ts
        self.settings = settings
        self._process_fn = process_fn
        self._raise = raise_exc
        self.created: list[tuple[str, str]] = []

    def create_mood_mashup_job(self, req):
        self.created.append(("mashup", req.mood))
        return SimpleNamespace(job_id="job_1", state=SimpleNamespace(value="completed"), publish_state=[])

    def create_generate_job(self, req):
        self.created.append(("generate", req.niche))
        return SimpleNamespace(job_id="job_1", state=SimpleNamespace(value="completed"), publish_state=[])

    def process(self, job):
        if self._raise:
            raise self._raise
        if self._process_fn:
            return self._process_fn(job)
        job.publish_state = [SimpleNamespace(platform="youtube", status="dryrun"),
                             SimpleNamespace(platform="instagram", status="dryrun")]
        return job


def _loop(settings=None, **orch_kw):
    from reelforge.control.automation import AutomationLoop

    settings = settings or _settings()
    ts = get_tenant_store(settings)
    bootstrap_self_account(ts)
    orch = _FakeOrch(ts, settings, **orch_kw)
    return AutomationLoop(settings=settings, orchestrator=orch), ts


def test_skips_when_disabled():
    loop, _ = _loop(settings=_settings(enabled=False))
    r = loop.run_cycle()
    assert r["action"] == "skipped" and "kill-switch" in r["reason"]


def test_skips_when_paused():
    loop, ts = _loop()
    ts.upsert_automation_state("self", paused=1, paused_reason="manual")
    r = loop.run_cycle()
    assert r["action"] == "skipped" and "paused" in r["reason"]


def test_publishes_records_and_rotates_pipeline():
    loop, ts = _loop()
    r = loop.run_cycle()
    assert r["action"] == "published"
    assert set(r["platforms"]) == {"youtube", "instagram"}
    state = ts.get_automation_state("self")
    assert state["consecutive_failures"] == 0
    assert state["paused"] == 0
    assert state["next_pipeline"] == "generate"  # toggled off the initial "mashup"
    assert ts.posted_today("self") == 1           # trend recorded for variety/dedup


def test_skips_at_cadence_cap():
    loop, ts = _loop(settings=_settings(start_cadence_per_day=2))
    for i in range(2):  # two posts already today
        ts.record_post(tenant_id="self", channel_id="ch", platform="youtube", reel_sha256=f"s{i}")
    r = loop.run_cycle()
    assert r["action"] == "skipped" and "cadence" in r["reason"]


def test_failure_pauses_after_threshold():
    loop, ts = _loop(settings=_settings(pause_after_failures=3), raise_exc=RuntimeError("boom"))
    assert loop.run_cycle()["action"] == "failed"
    assert loop.run_cycle()["action"] == "failed"
    assert not ts.get_automation_state("self").get("paused")   # not yet
    assert loop.run_cycle()["action"] == "failed"              # 3rd
    assert ts.get_automation_state("self")["paused"] == 1


def test_restriction_signal_pauses_immediately():
    loop, ts = _loop(raise_exc=RuntimeError("instagram api error (400): media rejected"))
    r = loop.run_cycle()
    assert r["action"] == "failed"
    state = ts.get_automation_state("self")
    assert state["paused"] == 1            # immediate, not after N failures
    assert state["consecutive_failures"] == 1


def test_ramp_up_after_clean_days():
    loop, ts = _loop(settings=_settings(start_cadence_per_day=2, target_cadence_per_day=6,
                                        ramp_clean_days_required=2, cadence_increment=1))
    yesterday = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    ts.upsert_automation_state("self", clean_days=2, last_success_at=yesterday, current_cadence=2)
    loop.run_cycle()
    assert ts.get_automation_state("self")["current_cadence"] == 3  # 2 + 1
