"""Safe-zone geometry tests (Phase 2.3) — face stays inside the 9:16 crop."""

from __future__ import annotations

from reelforge.render.safe_zone import clamp_crop_to_face

# Source 640x480 landscape -> cover 1080x1920: scale=4, visible strip = 270x480 (source px).
# Croppable slack: x=370, y=0 (full height visible).


def test_centered_face_stays_centered():
    cx, cy, fits = clamp_crop_to_face(320, 240, 80, 80, 640, 480)
    assert abs(cx - 0.5) < 1e-6
    assert abs(cy - 0.5) < 1e-6  # height fully visible -> centered
    assert fits is True


def test_right_edge_face_is_clamped_into_frame():
    # Face bbox [560,640] near the right edge of a 640px-wide source.
    cx, cy, fits = clamp_crop_to_face(600, 240, 80, 80, 640, 480)
    assert fits is True
    assert cx > 0.99  # crop pushed to the right so the face stays in the strip
    # The whole face must be inside the visible window at the returned crop.
    off = (640 - 270) * cx
    face_lo, face_hi = 600 - 40, 600 + 40
    assert off <= face_lo + 1 and off + 270 >= face_hi - 1


def test_oversized_face_does_not_fit():
    # Face wider than the 270px visible strip -> cannot fully fit.
    cx, cy, fits = clamp_crop_to_face(320, 240, 300, 300, 640, 480)
    assert fits is False
    assert 0.0 <= cx <= 1.0  # still returns a sane best-effort crop


def test_portrait_source_no_horizontal_crop():
    # 1080x1920 source already 9:16 -> no horizontal crop needed.
    cx, cy, fits = clamp_crop_to_face(540, 960, 200, 200, 1080, 1920)
    assert abs(cx - 0.5) < 1e-6
    assert fits is True


def test_left_edge_face_is_clamped_into_frame():
    # Face bbox [0,80] near the left edge.
    cx, cy, fits = clamp_crop_to_face(40, 240, 80, 80, 640, 480)
    assert fits is True
    assert cx < 0.01  # crop pushed to the left
