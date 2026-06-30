"""Safe-zone geometry: keep the speaker's whole face inside the 9:16 crop (Phase 2.3).

The render scales the source to COVER 1080x1920, then crops a vertical strip centered on
the active-speaker hint. A face near the edge of a landscape frame, or a large face, can
still be partly cut off. ``clamp_crop_to_face`` adjusts the crop center so the full face
bbox stays within the visible strip (when it fits), else centers it best-effort and reports
``fits=False`` so confidence is lowered downstream.
"""

from __future__ import annotations


def _clamp01(v: float) -> float:
    return max(0.0, min(1.0, v))


def _axis(center: float, size: float, src: float, vis: float) -> tuple[float, bool]:
    """Offset (0..1 of the croppable slack) that keeps a bbox centered+in-frame."""
    if vis >= src or src - vis <= 0:
        return 0.5, True  # no crop on this axis (already fits)
    # visible window = [off, off+vis]; bbox = [center-size/2, center+size/2].
    # fit requires off <= center-size/2 AND off >= center+size/2-vis.
    lo = center + size / 2 - vis  # min offset (right edge fits)
    hi = center - size / 2        # max offset (left edge fits)
    fits = lo <= hi               # i.e. size <= vis
    off_centered = center - vis / 2  # keeps the face centered
    off = min(max(off_centered, lo), hi) if fits else off_centered
    return _clamp01(off / (src - vis)), fits


def clamp_crop_to_face(
    face_cx: float, face_cy: float, face_w: float, face_h: float,
    src_w: int, src_h: int, out_w: int = 1080, out_h: int = 1920,
) -> tuple[float, float, bool]:
    """Return (crop_x, crop_y, fits) so the face bbox stays inside the visible 9:16 strip.

    All geometry in source pixels. crop_x/crop_y are 0..1 for the render's crop offset.
    """
    s = max(out_w / src_w, out_h / src_h)  # cover scale
    vis_w, vis_h = out_w / s, out_h / s
    cx, fx = _axis(face_cx, face_w, src_w, vis_w)
    cy, fy = _axis(face_cy, face_h, src_h, vis_h)
    return cx, cy, (fx and fy)
