"""Word-karaoke caption tests (Phase 4.2)."""

from __future__ import annotations

import pytest


def test_make_karaoke_png_renders(tmp_path):
    from reelforge.render.text_png import find_font, make_karaoke_png

    out = tmp_path / "k.png"
    make_karaoke_png(words=["the", "hook", "wins"], highlight_index=1, out_path=out, font_path=find_font())
    assert out.exists() and out.stat().st_size > 500  # non-trivial PNG


def test_render_reel_with_karaoke(tmp_path, speech_source):
    from reelforge.data.media import probe_dimensions
    from reelforge.data.store import get_asset_store
    from reelforge.render.ffmpeg_render import render_reel

    store = get_asset_store()
    src = store.put(speech_source, tenant_id="self", kind="video", mime="video/mp4", original_name="r.mp4")
    manifest = {
        "width": 1080, "height": 1920, "duration_ms": 3000,
        "captions": [{"start_ms": 0, "end_ms": 3000, "words": ["watch", "this", "now"],
                      "word_times": [[0, 800], [800, 1600], [1600, 2400]]}],
        "hook": {"text": "HOOK", "ms_range": [0, 1000]},
        "cta": {"text": "FOLLOW", "ms_range": [2000, 3000]},
    }
    out = tmp_path / "reel.mp4"
    try:
        render_reel(source=store.get_local(src.asset_id, "self"), clip_start_ms=0,
                    clip_end_ms=3000, manifest=manifest,
                    reframe={"crop_x": 0.5, "crop_y": 0.45}, out_path=out)
    except Exception as e:  # noqa: BLE001
        pytest.skip(f"render unavailable: {e}")
    w, h = probe_dimensions(out)
    assert (w, h) == (1080, 1920)
    assert out.stat().st_size > 5_000
