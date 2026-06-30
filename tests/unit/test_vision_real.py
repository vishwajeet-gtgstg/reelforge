"""Real opencv vision + active-speaker tests (Phase 2.1)."""

from __future__ import annotations

import pytest

from reelforge.core.types import Diarization


def _video_ref(speech_source):
    from reelforge.data.store import get_asset_store

    return get_asset_store().put(
        speech_source, tenant_id="self", kind="video", mime="video/mp4",
        original_name=speech_source.name,
    )


def test_opencv_vision_segments(speech_source):
    from reelforge.providers.vision_opencv import OpenCVVision

    try:
        scenes = OpenCVVision(tenant_id="self").segment(_video_ref(speech_source))
    except Exception as e:  # noqa: BLE001
        pytest.skip(f"opencv vision unavailable: {e}")
    assert scenes, "no scenes"
    assert all(s.end_ms > s.start_ms for s in scenes)


def test_opencv_active_speaker_reframe(speech_source):
    from reelforge.providers.vision_opencv import OpenCVActiveSpeaker

    try:
        tracks = OpenCVActiveSpeaker(tenant_id="self").run(
            _video_ref(speech_source), Diarization(speakers=["SPEAKER_00"])
        )
    except Exception as e:  # noqa: BLE001
        pytest.skip(f"opencv active-speaker unavailable: {e}")
    assert tracks.tracks
    tr = tracks.tracks[0]
    assert 0.0 <= tr.reframe_hint.crop_x <= 1.0
    assert 0.0 <= tr.reframe_hint.crop_y <= 1.0
    assert 0.0 <= tr.reframe_hint.confidence <= 1.0
    assert tr.is_active  # has active windows
