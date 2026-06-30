"""YouTube Analytics retention fetch tests (Phase 6.2)."""

from __future__ import annotations

import pytest


_SAMPLE_RESPONSE = {
    "columnHeaders": [
        {"name": "elapsedVideoTimeRatio"},
        {"name": "audienceWatchRatio"},
        {"name": "relativeRetentionPerformance"},
    ],
    "rows": [
        [0.0, 1.0, 1.1],
        [0.1, 0.93, 1.1],
        [0.3, 0.72, 1.05],
        [0.5, 0.55, 1.0],
        [0.75, 0.47, 0.98],
        [1.0, 0.43, 0.95],
    ],
}


def test_fetch_parses_analytics_response(monkeypatch):
    from reelforge.publish import retention_youtube as rymod
    from reelforge.publish.retention_youtube import fetch_retention

    class _Creds:
        token = "ya29.fake"
        expired = False
        refresh_token = None

        def refresh(self, req):
            pass

    monkeypatch.setattr(rymod, "_analytics_get", lambda url, params, token: _SAMPLE_RESPONSE)
    snap = fetch_retention(_Creds(), "vid_123")
    assert snap is not None
    assert len(snap.curve) == 6
    assert snap.curve[0].watch_ratio == 1.0
    assert snap.relative_retention == 1.1
    assert snap.spikes  # the strong-hook hold at 0.0/0.1 is a spike


def test_fetch_returns_none_on_api_error(monkeypatch):
    from reelforge.publish import retention_youtube as rymod
    from reelforge.publish.retention_youtube import fetch_retention

    class _Creds:
        token = "ya29.fake"
        expired = False
        refresh_token = None

    def boom(*a, **k):
        raise RuntimeError("network down")

    monkeypatch.setattr(rymod, "_analytics_get", boom)
    assert fetch_retention(_Creds(), "vid_x") is None  # graceful -> agent uses synthetic


def test_agent_falls_back_to_synthetic_without_creds():
    """With no YouTube connection/token, the agent returns the synthetic snapshot."""
    from reelforge.agents.base import StepContext
    from reelforge.agents.retention_analytics import RetentionAnalyticsAgent
    from reelforge.core.config import load_config
    from reelforge.data.store import get_asset_store
    from reelforge.tenant.bootstrap import bootstrap_self_account
    from reelforge.tenant.store import get_tenant_store

    bootstrap_self_account(get_tenant_store())  # PENDING connection, no token
    ctx = StepContext(registry=None, assets=get_asset_store(), settings=load_config(),
                      tenant_id="self", tenant_store=get_tenant_store())  # type: ignore[arg-type]
    snap = RetentionAnalyticsAgent().run(ctx, video_id="vid_1", channel_id="c")
    assert snap.curve[0].watch_ratio == 1.0  # synthetic
