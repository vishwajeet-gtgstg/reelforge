"""Virality scorer tests (Phase 3.2): explainable with no LLM; enriched when present."""

from __future__ import annotations

from reelforge.agents.base import StepContext
from reelforge.agents.virality_scorer import ViralityScorerAgent
from reelforge.core.types import (
    ChannelProfile,
    ClipCandidate,
    SpeakerTracks,
    Transcript,
)
from reelforge.data.store import get_asset_store


class _Meta:
    name = "broken"


class _BrokenLLM:
    meta = _Meta()

    def complete_json(self, *a, **k):
        raise RuntimeError("no LLM")


class _BrokenReg:
    def get(self, _cap):
        return _BrokenLLM()


def _ctx():
    return StepContext(registry=_BrokenReg(), assets=get_asset_store(), settings=None,
                       tenant_id="self")  # type: ignore[arg-type]


def test_scorer_explainable_without_llm():
    cands = [
        ClipCandidate(start_ms=0, end_ms=30000, hook_text="Why do reels go viral?",
                      body_text="the body", cta_text="Follow",
                      score_breakdown={"hook": 1.0, "energy": 0.8}),
        ClipCandidate(start_ms=30000, end_ms=60000, hook_text="Tip number three",
                      body_text="more body", cta_text="",
                      score_breakdown={"hook": 0.4, "energy": 0.3}),
    ]
    scored = ViralityScorerAgent().run(_ctx(), cands, Transcript(asset_id="x"),
                                       ChannelProfile(channel_id="c"), SpeakerTracks())
    assert len(scored) == 2
    for s in scored:
        assert 0 <= s.score <= 100
        names = {f.name for f in s.factors}
        assert "hook_strength" in names and "llm_judgment" not in names  # broken LLM -> no enrichment
    # The stronger-hook clip scores higher.
    assert scored[0].score >= scored[1].score
    # Missing-CTA risk surfaced for the second clip.
    assert any("CTA" in r for r in scored[1].risks)


def test_scorer_llm_enrichment_blends():
    """A working LLM adds an llm_judgment factor and blends the score toward its value."""
    calls = {"n": 0}

    class _GoodLLM:
        meta = type("M", (), {"name": "openai_compat"})()

        def complete_json(self, system, user, json_schema=None):
            calls["n"] += 1
            return {"items": [{"clip_id": "C1", "score": 95, "reason": "tight hook",
                               "risk": "needs B-roll"}]}

    class _Reg:
        def get(self, _cap):
            return _GoodLLM()

    ctx = StepContext(registry=_Reg(), assets=get_asset_store(), settings=None, tenant_id="self")  # type: ignore[arg-type]
    cands = [ClipCandidate(clip_id="C1", start_ms=0, end_ms=30000, hook_text="x",
                           body_text="y", cta_text="z", score_breakdown={"hook": 0.5, "energy": 0.5})]
    scored = ViralityScorerAgent().run(ctx, cands, Transcript(asset_id="x"),
                                       ChannelProfile(channel_id="c"), SpeakerTracks())
    assert calls["n"] == 1  # exactly one batched call
    names = {f.name for f in scored[0].factors}
    assert "llm_judgment" in names
    assert any("LLM upside" in r for r in scored[0].risks)
