"""Real reel rendering with ffmpeg (Phase 4.1).

Produces an actual 9:16 H.264 MP4 from the normalized master + ReelManifest:
  - crop to 9:16 using the active-speaker reframe hint (keeps the speaker centered)
  - burn word-timed karaoke captions + a hook line + a CTA line (ASS subtitles)
  - normalize audio to -14 LUFS true-peak -1 dB (platform loudness target)
  - single encode: H.264 high@4.2, yuv420p, +faststart (generation-loss discipline)

No new heavy deps — plain ffmpeg subprocess + a hand-built ASS file. Flux B-roll /
subject-locked thumbnails (diffusion) are deferred to Phase 8 to protect the 16GB M3.
"""

from reelforge.render.ass import build_ass
from reelforge.render.ffmpeg_render import make_thumbnail, measure_lufs, render_reel

__all__ = ["build_ass", "render_reel", "measure_lufs", "make_thumbnail"]
