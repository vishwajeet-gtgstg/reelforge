"""LLM provider + copywriting tests (Phase 3.1).

The real-LLM test skips if no backend is reachable (Ollama not running / no API key) —
that's the whole point of graceful degradation. The copywriting-fallback test is pure.
"""

from __future__ import annotations

import pytest


def test_openai_compat_llm_complete_or_skip():
    from reelforge.providers.llm_openai_compat import OpenAICompatLLM

    llm = OpenAICompatLLM(tenant_id="self")
    try:
        out = llm.complete("You are a test echo.", "Reply with the single word: PONG")
    except Exception as e:  # noqa: BLE001  (no LLM reachable -> skip, not fail)
        pytest.skip(f"no LLM backend reachable: {e}")
    assert isinstance(out, str)
    assert len(out) > 0


def test_copywriting_fallback_when_llm_unavailable():
    """generate_copy returns None on any LLM failure; fallback_copy gives defaults."""
    from reelforge.publish.copywriting import fallback_copy, generate_copy

    class BrokenLLM:
        def complete_json(self, *a, **k):
            raise RuntimeError("no LLM")

    assert generate_copy(BrokenLLM(), body="x", hook="y") is None
    title, tags = fallback_copy("My hook", "body text")
    assert title == "My hook"
    assert tags and all(isinstance(t, str) for t in tags)


def test_clip_discovery_falls_back_when_llm_broken(speech_source):
    """clip_discovery still produces candidates when the LLM throws on every call."""
    from reelforge.agents.base import StepContext
    from reelforge.agents.clip_discovery import ClipDiscoveryAgent
    from reelforge.core.types import ChannelProfile, Diarization, Transcript, TranscriptSegment
    from reelforge.data.store import get_asset_store

    class BrokenLLM:
        def complete(self, *a, **k):
            raise RuntimeError("no LLM")

    class Reg:
        def get(self, _cap):
            return BrokenLLM()

    store = get_asset_store()
    ref = store.put(speech_source, tenant_id="self", kind="video", mime="video/mp4",
                    original_name=speech_source.name)
    seg = TranscriptSegment(seg_id="s0", start_ms=0, end_ms=10000, text="the hook line",
                            speaker="SPEAKER_00")
    tr = Transcript(asset_id=ref.asset_id, segments=[seg], detected_langs=["en"],
                    diarization=Diarization(speakers=["SPEAKER_00"]))
    ctx = StepContext(registry=Reg(), assets=store, settings=None, tenant_id="self")  # type: ignore[arg-type]
    cands = ClipDiscoveryAgent().run(ctx, segments=[], transcript=tr, tracks=None,
                                     profile=ChannelProfile(channel_id="c"),
                                     audio_events={"energy": [0.5]})
    assert cands, "clip_discovery must still produce candidates without an LLM"
    assert cands[0].hook_text == "the hook line"  # fell back to raw line
