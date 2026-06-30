"""Diarization tests (Phase 1.2).

The real pyannote path needs HF_TOKEN + the gated model (unavailable here) — we verify
the graceful single-speaker fallback and the speaker->segment assignment logic.
"""

from __future__ import annotations

import pytest

from reelforge.core.types import Diarization, Transcript, TranscriptSegment


def test_pyannote_fallback_without_hf_token(speech_source, monkeypatch):
    from reelforge.data.store import get_asset_store
    from reelforge.providers.diarization_pyannote import PyannoteDiarization

    monkeypatch.delenv("HF_TOKEN", raising=False)
    store = get_asset_store()
    ref = store.put(speech_source, tenant_id="self", kind="audio", mime="audio/wav", original_name="a.wav")
    d = PyannoteDiarization(tenant_id="self").diarize(ref)
    assert d.speakers == ["SPEAKER_00"]  # graceful fallback, pipeline intact


def test_assign_speakers_by_midpoint():
    from reelforge.agents.transcription import _assign_speakers

    tr = Transcript(asset_id="x", segments=[
        TranscriptSegment(seg_id="s0", start_ms=0, end_ms=5000, text="hello"),
        TranscriptSegment(seg_id="s1", start_ms=5000, end_ms=10000, text="world"),
    ])
    dia = Diarization(speakers=["SPEAKER_00", "SPEAKER_01"],
                      turns=[(0, 4500, "SPEAKER_00"), (4500, 10000, "SPEAKER_01")])
    _assign_speakers(tr, dia)
    assert tr.segments[0].speaker == "SPEAKER_00"  # midpoint 2500 -> first turn
    assert tr.segments[1].speaker == "SPEAKER_01"  # midpoint 7500 -> second turn


def test_assign_speakers_noop_without_turns():
    from reelforge.agents.transcription import _assign_speakers

    tr = Transcript(asset_id="x", segments=[
        TranscriptSegment(seg_id="s0", start_ms=0, end_ms=1000, text="x", speaker="SPEAKER_00")])
    _assign_speakers(tr, Diarization(speakers=["SPEAKER_00"]))  # no turns
    assert tr.segments[0].speaker == "SPEAKER_00"  # unchanged
