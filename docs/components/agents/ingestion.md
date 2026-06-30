---
id: ingestion
kind: agent
status: done
phase: 0
depends_on: [data_plane]
config_keys: [REELFORGE__CONTROL__DISK_WATERMARK_GB]
contract: {input: FilePart{uri}, output: [AssetRef(normalized), AssetRef(audio)]}
acceptance_tests: [tests/integration/test_pipeline.py]
---

# Ingestion

## Purpose
Download/validate/normalize the source; content-address it; probe duration/dimensions;
extract audio. Phase 0: content-address + ffprobe (no re-encode). Phase 1: normalize to
CFR H.264/AAC master, extract real audio, VAD pre-pass.

## Edge Cases
1. Duplicate re-upload → content-addressed dedupe short-circuits (`exists(asset_id)`).
2. ffprobe absent → fall back to default duration (60s); never hard-fail in dry-run.
3. Variable-framerate / HDR / 10-bit → normalize CFR + tonemap at ingest (Phase 1).
4. Disk near-full → `disk_watermark_gb` pauses ingestion.

## Build / Acceptance
`agents/ingestion.py`; e2e produces normalized + REAL audio AssetRefs (ffmpeg 16k mono;
placeholder fallback if ffmpeg absent). Verified by `tests/integration/test_pipeline_real_asr.py`.
