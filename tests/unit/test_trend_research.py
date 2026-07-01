"""G4 trend research tests: GDELT parsing + agent aggregation + offline fallback."""

from __future__ import annotations


_GDELT_RESPONSE = {
    "articles": [
        {"title": "Inflation cools as markets rally on rate-cut hopes", "url": "https://x/a"},
        {"title": "New tax rule could change how creators report income", "url": "https://x/b"},
        {"title": "Why this index fund quietly beats 90% of advisors", "url": "https://x/c"},
    ]
}


def test_gdelt_fetch_parses_articles(monkeypatch):
    from reelforge.agents.trend import gdelt

    monkeypatch.setattr(gdelt, "_http_get", lambda params: _GDELT_RESPONSE)
    signals = gdelt.fetch("personal finance", limit=3)
    assert len(signals) == 3
    assert all(s.source == "gdelt" and s.url for s in signals)
    assert signals[0].text.startswith("Inflation")


def test_agent_aggregates_real_gdelt(monkeypatch):
    """GDELT returns real signals (reddit/YouTube gated -> empty) -> report is trend-driven."""
    from reelforge.agents.base import StepContext
    from reelforge.agents.trend import gdelt
    from reelforge.agents.trend_research import TrendResearchAgent
    from reelforge.core.config import load_config
    from reelforge.data.store import get_asset_store

    monkeypatch.setattr(gdelt, "_http_get", lambda params: _GDELT_RESPONSE)
    monkeypatch.delenv("REDDIT_CLIENT_ID", raising=False)
    monkeypatch.delenv("YOUTUBE_API_KEY", raising=False)
    ctx = StepContext(registry=None, assets=get_asset_store(), settings=load_config())  # type: ignore[arg-type]
    report = TrendResearchAgent().run(ctx, "personal finance")
    assert len(report.trending_topics) >= 3
    assert report.rising_hooks[0].startswith("Inflation")  # real GDELT title drives the hook
    assert report.suggested_audio_names  # curated audio always present


def test_agent_offline_falls_back_to_curated(monkeypatch):
    """All real sources empty -> curated hooks so the script step still runs."""
    from reelforge.agents.base import StepContext
    from reelforge.agents.trend import gdelt
    from reelforge.agents.trend_research import TrendResearchAgent
    from reelforge.core.config import load_config
    from reelforge.data.store import get_asset_store

    monkeypatch.setattr(gdelt, "_http_get", lambda params: {})
    ctx = StepContext(registry=None, assets=get_asset_store(), settings=load_config())  # type: ignore[arg-type]
    report = TrendResearchAgent().run(ctx, "personal finance")
    assert report.rising_hooks  # curated fallback
    assert report.trending_topics == []
