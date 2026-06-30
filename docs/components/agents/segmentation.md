---
id: segmentation
kind: agent
status: done
phase: 0
depends_on: [providers:vision, providers:llm]
contract: {input: [AssetRef, Transcript], output: [SceneSegment]}
acceptance_tests: [tests/integration/test_pipeline.py]
---

# Segmentation

## Purpose
Split the source into coherent scenes/shots with topic labels + keywords (informs
clip boundaries and B-roll context). Phase 0 returns fixture scenes aligned to
transcript segments; Phase 2 uses opencv shot detection + an LLM topic labeler.

## Edge Cases
1. Single long take (no shot boundaries) → segment by transcript topic changes instead.
2. Topic labels wrong → keep keywords as the durable signal; labels are advisory.

## Build / Acceptance
Phase 2 wires opencv + MediaPipe + LLM labeling. DryRun covers Phase 0.
