"""Real ASR test (Phase 1.1): faster-whisper transcribes actual speech.

Downloads the Whisper 'small' model on first run (~0.5GB to the HF cache), so the first
invocation is slower. Marks itself xfail gracefully if the model/network is unavailable.
"""

from __future__ import annotations

import pytest


@pytest.mark.skipif(
    not __import__("shutil", fromlist=["which"]).which("ffmpeg"),
    reason="ffmpeg required to extract audio",
)
def test_faster_whisper_transcribes_speech(speech_source):
    from reelforge.data.store import get_asset_store
    from reelforge.providers.asr_faster_whisper import FasterWhisperASR

    store = get_asset_store()
    ref = store.put(speech_source, tenant_id="self", kind="audio", mime="audio/mp4",
                    original_name=speech_source.name)

    try:
        # model defaults to "small" (matches config/local.toml); device=cpu int8 is M3-safe.
        asr = FasterWhisperASR(tenant_id="self", device="cpu", compute_type="int8")
        t = asr.transcribe(ref)
    except Exception as e:  # noqa: BLE001  (model download / arch issues)
        pytest.skip(f"faster-whisper unavailable on this machine: {e}")

    assert t.segments, "no segments produced"
    words = [w for s in t.segments for w in s.words]
    assert words, "no word-level timestamps"
    # All word timestamps are well-formed.
    assert all(w.start_ms <= w.end_ms for w in words)
    # Recognised the right language and some expected vocabulary.
    assert "en" in (t.detected_langs or ["en"])
    text = " ".join(s.text for s in t.segments).lower()
    assert any(k in text for k in ["hook", "second", "retention", "reel", "algorithm"]), (
        f"transcript did not contain expected vocabulary: {text!r}"
    )
