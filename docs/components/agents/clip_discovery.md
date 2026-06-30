---
id: clip-discovery
kind: agent
status: done
phase: 0
depends_on: [transcription, segmentation, active_speaker, channel-profile, providers:llm, providers:audio_events]
config_keys: [REELFORGE__PROVIDERS__LLM]
contract:
  input: [Segments, Transcript, SpeakerTracks, ChannelProfile, AudioEvents]
  output: [ClipCandidate]
acceptance_tests: [tests/integration/test_pipeline.py]
---

# Clip Discovery

## Purpose
The brain of "what to clip". Combines transcript, scenes, speaker tracks, audio
events, and the channel profile to propose candidate clips — each with a hook, body,
CTA, a human-readable `why[]`, and a heuristic score breakdown. **Retention-aware**:
the ChannelProfile biases hook length / duration / topic toward what has historically
held THIS channel's viewers.

## Contract
- Input: `Segments[]`, `Transcript`, `SpeakerTracks`, `ChannelProfile`, `AudioEvents{energy,...}`.
- Output: `ClipCandidate[]{clip_id, start_ms, end_ms, hook_text, body_text, cta_text, why[], score_breakdown}`.
- Selection (top-N) happens later in the orchestrator (`prefs.max_per_source`).

## Dependencies
LLM provider (polish hooks/CTAs/reasons), AudioEvents (energy windows), ChannelProfile.

## Config
`providers.llm` (dryrun now → ollama-qwen3 in Phase 3).

## Edge Cases
1. Hinglish/code-switch transcript → keep per-word lang tags; don't force-translate hooks.
2. Very short source (< target duration) → one candidate spanning the whole source.
3. No speaker tracks (vision miss) → still propose clips; `face_time` factor degrades.
4. LLM returns empty hook → fall back to the raw first-line text.
5. Audio energy unavailable → default 0.5 (neutral), don't block.
6. Whisper hallucination on silence (Phase 1) → VAD pre-pass; discovery downweights near-zero-energy windows.

## Build Steps
`src/reelforge/agents/clip_discovery.py`. Phase 3: replace heuristic polish with LLM
structured output (json_schema) via `LLMProvider.complete(..., json_schema=...)`.

## Acceptance Tests
e2e produces ≥1 candidate with non-empty `why[]`.

## Changelog
- phase 0: deterministic heuristic discovery over transcript windows.
