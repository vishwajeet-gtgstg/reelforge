"""Safety gate tests (Phase 5.3) — cadence, duplicate, min-gap, banned-text."""

from __future__ import annotations

from reelforge.core.config import load_config
from reelforge.core.types import AssetRef, PublishRequest, Snippet
from reelforge.publish.safety import SafetyGate
from reelforge.tenant.store import get_tenant_store


def _post(*, sha: str = "a" * 64, platform: str = "youtube", text: str = "ok") -> PublishRequest:
    return PublishRequest(
        reel_ref=AssetRef(asset_id=sha, tenant_id="self", kind="reel", mime="video/mp4",
                          width=1080, height=1920, duration_ms=30_000, uri="asset://" + sha),
        snippet=Snippet(title=text, description=text), platform=platform, hook=text, body=text,
    )


def test_allows_when_clean():
    ok, reason = SafetyGate(load_config()).check(_post(), get_tenant_store(), "self")
    assert ok and reason == "ok"


def test_blocks_duplicate_reel():
    store = get_tenant_store()
    store.record_post(tenant_id="self", channel_id="c", platform="youtube", reel_sha256="a" * 64)
    ok, reason = SafetyGate(load_config()).check(_post(sha="a" * 64), store, "self")
    assert not ok and "duplicate" in reason


def test_blocks_cadence_cap():
    store = get_tenant_store()
    s = load_config()
    for i in range(s.safety.cadence_max_per_day):
        store.record_post(tenant_id="self", channel_id="c", platform="youtube",
                          reel_sha256=f"{i:x}" * 64)
    ok, reason = SafetyGate(s).check(_post(sha="b" * 64), store, "self")
    assert not ok and "cadence" in reason


def test_blocks_min_gap():
    store = get_tenant_store()
    store.record_post(tenant_id="self", channel_id="c", platform="youtube", reel_sha256="z" * 64)
    ok, reason = SafetyGate(load_config()).check(_post(sha="b" * 64), store, "self")
    assert not ok and "min gap" in reason


def test_blocks_banned_text():
    store = get_tenant_store()
    s = load_config()
    s.safety.banned_patterns = ["spammy"]
    ok, reason = SafetyGate(s).check(_post(text="this is spammy content"), store, "self")
    assert not ok and "banned text" in reason


def test_different_platforms_independent():
    store = get_tenant_store()
    store.record_post(tenant_id="self", channel_id="c", platform="youtube", reel_sha256="a" * 64)
    # Same reel to a DIFFERENT platform is allowed (not a duplicate there).
    ok, _ = SafetyGate(load_config()).check(_post(sha="a" * 64, platform="instagram"), store, "self")
    assert ok
