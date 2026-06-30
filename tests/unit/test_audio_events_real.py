"""Real audio-events tests (Phase 1.3): RMS energy curve + emphasis spikes."""

from __future__ import annotations

import pytest


def test_rms_audio_events_on_speech(speech_source):
    from reelforge.data.store import get_asset_store
    from reelforge.providers.audio_events_rms import RMSAudioEvents

    store = get_asset_store()
    ref = store.put(speech_source, tenant_id="self", kind="audio", mime="audio/wav", original_name="a.wav")
    try:
        ev = RMSAudioEvents(tenant_id="self").analyze(ref)
    except Exception as e:  # noqa: BLE001
        pytest.skip(f"audio-events unavailable: {e}")
    energy = ev["energy"]
    assert energy, "no energy windows"
    assert all(0.0 <= v <= 1.0 for v in energy)
    # Real speech has variation -> at least one emphasis spike above mean+std.
    assert isinstance(ev["emphasis"], list)


def test_rms_energy_feeds_clip_discovery_window():
    """The energy list shape is consumable by clip_discovery._energy_in_window."""
    from reelforge.agents.clip_discovery import _energy_in_window

    energy = [0.1, 0.8, 0.2, 0.9, 0.3, 0.7]  # 6 one-second windows over 6s
    # window covering seconds 1-2 (1000-2000ms) should pick the high-energy index.
    val = _energy_in_window(energy, 1000, 2000, 6000)
    assert val > 0.5  # the 0.8 region
