---
id: providers-asr
kind: provider
status: done
phase: 1
depends_on: [data_plane]
config_keys: [REELFORGE__PROVIDERS__ASR, REELFORGE__PROVIDERS__ASR_FASTER_WHISPER__MODEL]
contract: {input: AssetRef(audio), output: Transcript}
acceptance_tests: [tests/unit/test_asr_real.py, tests/integration/test_pipeline_real_asr.py]
---

# Provider: ASR (faster-whisper)

## Purpose
Real speech-to-text via **faster-whisper** (CTranslate2 backend, CPU int8 — no torch,
no GPU). Produces word-level timestamps, language detection, VAD-filtered segments.
Mapped to ReelForge's `Transcript`. This is the Phase 1.1 path to real transcription.

## Contract
- Input: `AssetRef` (audio or video). Resolved via `AssetStore.get_local`; video is
  extracted to 16kHz mono WAV with ffmpeg for robustness.
- Output: `Transcript{segments[].words[]{start_ms,end_ms,text,score}, detected_langs[], diarization}`.
- Diarization is a single `SPEAKER_00` here; real diarization lands in Phase 1.2 (pyannote).

## License
faster-whisper = **MIT**; Whisper model weights = **MIT**. Allowed by the registry.

## Config (`config/local.toml`)
```toml
[providers]
asr = "faster-whisper"
[providers.asr_faster_whisper]
model = "small"          # tiny|base|small|medium|large-v3
device = "cpu"           # safest on M3; "auto" may pick MPS
compute_type = "int8"    # int8 = lightest RAM
```
**M3/16GB guidance:** "small" + int8 is the safe default (~0.5–1GB RAM). Bump to
`medium` for better Hinglish accuracy if RAM allows; reserve `large-v3` for a GPU box.

## Edge Cases
1. **Hinglish/code-switch** → large-v3 has the best coverage; "small" is weaker. Keep
   per-word lang tags downstream.
2. **Hallucination on silence** → `vad_filter=True` drops non-speech; hallucination
   pattern filter is a Phase 1.3 addition.
3. **Video container decode** → extract WAV via ffmpeg (avoids pyav edge cases).
4. **Model download** → first run downloads ~0.5GB to the HF cache; subsequent runs cached.
5. **MPS OOM** → device="cpu" int8 is the guardrail; never overlap with another heavy
   model (registry `big_slots`).

## Swap path
`asr = "deepgram-api"` (paid, fast) or WhisperX (adds forced alignment) — same Protocol.

## Build / Acceptance
`src/reelforge/providers/asr_faster_whisper.py`. Tests transcribe
`tests/golden/sample_speech.mp4` and assert non-empty segments + word timestamps +
keyword presence.
