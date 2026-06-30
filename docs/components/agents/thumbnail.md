---
id: thumbnail
kind: agent
status: done
phase: 0
depends_on: [providers:image_gen]
contract: {input: [AssetRef(reel), ScoredClip], output: AssetRef(thumb)}
acceptance_tests: [tests/integration/test_pipeline.py]
---

# Thumbnail

## Purpose
Generate/select a click-worthy thumbnail + a JPG variant. The JPG fallback exists
because of the YouTube `thumbnails.set` Shorts bug (see publishing_youtube).

## Edge Cases
1. Shorts thumbnail bug → also produce a JPG; rely on the cover-frame workaround.
2. Subject-locked faces (future) → Flux-dev LoRA behind a feature flag + license opt-in.

## Build / Acceptance
Phase 4 wires Flux.1-schnell; Phase 8 adds subject-locked LoRA. DryRun covers Phase 0.
