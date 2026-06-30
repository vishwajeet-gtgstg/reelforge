---
id: active-speaker
kind: agent
status: done
phase: 0
depends_on: [providers:active_speaker, providers:vision]
contract: {input: [AssetRef, Transcript], output: SpeakerTracks}
acceptance_tests: [tests/integration/test_pipeline.py]
---

# Active Speaker

## Purpose
Face↔voice sync ("who is talking") → `SpeakerTracks` with `reframe_hint` (crop_x/y/scale)
that keeps the active speaker inside the 9:16 safe zone when reframing a landscape source.

## Edge Cases
1. Multi-cam / hard cuts → confidence threshold; on miss, degrade to face-only (InsightFace) and flag `confidence`.
2. Two speakers → multiple tracks; composition picks the active one per window.
3. No face detected → reframe_hint defaults to center; face_time factor degrades.

## Build / Acceptance
Phase 2 wires TalkNet-ASD/Light-ASD + InsightFace + MediaPipe. DryRun covers Phase 0.
