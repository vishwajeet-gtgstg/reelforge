# Providers — capability → impl table

Plug-and-play: implement the Protocol + `@provider(meta)` + flip `providers.<cap>` in
TOML. The registry license-gates blocks non-commercial weights by default (see
[subsystems/legal.md](../subsystems/legal.md)).

| Capability | Protocol | Phase 0 default | Real/local swap | Paid/cloud swap | License note |
|---|---|---|---|---|---|
| asr | `ASRProvider.transcribe` | `dryrun` | `faster-whisper` (large-v3) | Deepgram API | open |
| diarization | `DiarizationProvider.diarize` | `dryrun` | `pyannote-community-1` | NeMo MSDD (non-gated) | CC-BY-4.0; **never pyannote-3.1** |
| active_speaker | `ActiveSpeakerProvider.run` | `dryrun` | TalkNet-ASD / Light-ASD | cloud CV | open |
| vision | `VisionProvider.segment` | `dryrun` | opencv + MediaPipe + InsightFace | SAM2/RVM matting | open |
| audio_events | `AudioEventsProvider.analyze` | `dryrun` | openSMILE + laugh det | emotion2vec | open |
| llm | `LLMProvider.complete/embed` | `dryrun` | Ollama Qwen3/DeepSeek | LiteLLM → OpenAI/Anthropic/Groq | open |
| embedding | `EmbeddingProvider.embed` | `dryrun` | bge-small | hosted API | open |
| image_gen | `ImageGenProvider.generate` | `dryrun` | Flux.1-schnell | SDXL; hosted | **Flux-dev = non-commercial (opt-in)** |
| tts | `TTSProvider.synthesize` | `dryrun` | CosyVoice2 | Kokoro (no clone) | **never XTTS-v2/F5-TTS** |
| video_gen | `VideoGenProvider.generate` | `dryrun` | LTX-Video | Wan 2.2 / HunyuanVideo (GPU) | per-model |

Adding a provider = the `reelforge:add-provider` skill. Each real provider gets its
own spec here when built (e.g. `asr.md`, `llm.md`).
