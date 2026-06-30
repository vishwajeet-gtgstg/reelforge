---
id: reel-composition
kind: agent
status: done
phase: 0
depends_on: [virality-scorer, transcription, active_speaker, providers:image_gen]
config_keys: []
contract:
  input: [ScoredClip, AssetRef(normalized), Transcript, SpeakerTracks]
  output: docs/contracts/manifest.schema.json
acceptance_tests: [tests/integration/test_pipeline.py]
---

# Reel Composition

## Purpose
Render a 9:16 reel + its `ReelManifest`: reframe (keep active speaker in the safe
zone), word-timed captions, B-roll, hook + CTA cards, audio normalized to -14 LUFS.
**Phase 0 builds the manifest + materialises a placeholder asset; Phase 4 swaps in
the real ffmpeg render using this exact manifest.**

## Contract
- Input: selected `ScoredClip`, normalized `AssetRef`, `Transcript`, `SpeakerTracks`.
- Output: `FilePart{uri:reel_9_16}` + `ReelManifest{captions, broll, hook, cta, reframes, lufs}`.
- Media policy: reel is a `FilePart{uri}` (content-addressed), never inline.

## Dependencies
ImageGen provider (B-roll), ffmpeg (Phase 4 render), active-speaker reframe hints.

## Edge Cases
1. Landscape→9:16 drops faces → use `reframe_hint` so the speaker stays in the central column; **safe-zone validator** (Phase 4) rejects reels with faces outside it.
2. Captions/emojis overlap face or YT/IG UI chrome → per-platform safe-zone templates + vision check pre-publish (Phase 4).
3. LUFS mismatch (YT ~-14, IG aggressive) → measure + normalize to -14 LUFS true-peak -1 dB; log measured value in manifest.
4. Generation loss → render once from the normalized master (never from a previous reel).
5. Variable-framerate phone source → normalize CFR at ingest (Phase 1).
6. HDR/10-bit → tonemap to 8-bit SDR at ingest (Phase 1).
7. Codec/level rejection → H.264 high@4.2, yuv420p, +faststart.

## Build Steps
`src/reelforge/agents/reel_composition.py` calls `reelforge.render.render_reel(...)` when
`providers.dryrun_all` is false (and ffmpeg present); otherwise a placeholder asset. Render
lives in `src/reelforge/render/` (crop 9:16 → overlay PNG captions/hook/CTA → loudnorm -14 →
H.264 encode). LUFS measured and written to the manifest.

## Acceptance Tests
`tests/integration/test_pipeline_real_render.py`: reel is a valid 1080x1920 mp4, ~clip
duration, LUFS measured near -14, real thumbnail PNG.

## Changelog
- phase 0: manifest build + placeholder asset.
- phase 4.1: REAL ffmpeg render (overlay-based captions; phrase-level). Word-karaoke = 4.2.
