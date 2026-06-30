---
id: transcription
kind: agent
status: done
phase: 0
depends_on: [providers:asr, providers:diarization, providers:audio_events]
config_keys: [REELFORGE__PROVIDERS__ASR, REELFORGE__PROVIDERS__DIARIZATION]
contract: {input: AssetRef(audio), output: Transcript}
acceptance_tests: [tests/unit/test_providers.py, tests/integration/test_pipeline.py]
---

# Transcription

## Purpose
ASR + speaker diarization → word-level `Transcript` (per-word start/end/text/speaker/lang)
+ language detection + audio-event analysis. Hinglish-aware.

## Edge Cases
1. Hinglish/code-switch → Whisper large-v3 with per-segment lang tags (Phase 1).
2. Whisper hallucination on silence → Silero VAD pre-pass + hallucination-pattern filter.
3. Diarization HF gating → `HF_TOKEN` runbook; NeMo MSDD non-gated fallback.
4. Speaker-count errors → merge similar-embedding speakers; expose uncertainty.
5. Non-commercial pyannote-3.1 → registry-blocked; use community-1 (CC-BY-4.0).

## Build / Acceptance
Phase 1.1 wired faster-whisper (ASR); Phase 1.2 wired pyannote community-1 (diarization,
HF-gated, graceful single-speaker fallback). Speaker turns map onto transcript segments by
midpoint overlap (`transcription._assign_speakers`). openSMILE audio-events = Phase 1.3.
