# Subsystem: Render

**Files:** `src/reelforge/render/` (`ffmpeg_render.py`, `text_png.py`, `ass.py`)

Turns a normalized master + `ReelManifest` into a real 9:16 H.264 MP4.

- **Pipeline:** trim → scale-to-cover 1080x1920 → crop (reframe-aware, keeps speaker
  centered) → overlay hook/CTA/caption PNGs (timed) → loudnorm -14 LUFS → single H.264
  high@4.2 yuv420p +faststart encode (generation-loss discipline).
- **Why PNG overlays:** this machine's ffmpeg lacks libass/drawtext, so text is drawn with
  Pillow (`text_png.py`) onto transparent 1080x1920 PNGs and composited via `overlay`
  with `enable=between(t,s,e)`. When a libass ffmpeg is available, `ass.py` provides a
  richer word-karaoke path (Phase 4.2).
- **LUFS:** measured post-render via `loudnorm=...:print_format=json` and stored on the manifest.
- **Thumbnail:** `make_thumbnail` extracts a 9:16 PNG frame (Flux subject-locked = Phase 8).
- **Edge cases handled:** audio-less sources (skip loudnorm), font fallback, text sanitizing
  (`%`/`\`), file-safe temp paths, **safe-zone crop** (`safe_zone.py`: clamps the 9:16 crop so
  the full face bbox stays in frame). Word-karaoke captions remain Phase 4.2.
