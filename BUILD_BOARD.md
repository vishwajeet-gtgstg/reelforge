# BUILD_BOARD.md — Status Board

> Machine-parseable source of truth for what's built. Update this after every
> component build/run (the `reelforge:build-component` skill does it automatically).
> Format: `| component | phase | status | blocked_by | notes |`

**Legend:** ✅ done · 🚧 in-progress · ⬜ todo

## Phase 0 — Skeleton + dry-run (no posts, no heavy models) ✅

| Component | Path | Status | Notes |
|---|---|---|---|
| repo + pyproject + docs skeleton | `/` | ✅ | uv src-layout, Apache-2.0 |
| core (types/ids/errors/config/logging) | `src/reelforge/core/` | ✅ | |
| data plane (AssetStore) | `src/reelforge/data/` | ✅ | LocalAssetStore, content-addressed |
| providers (registry + DryRun x10) | `src/reelforge/providers/` | ✅ | license-gating + tiered fallback |
| tenant (models + sqlite + bootstrap) | `src/reelforge/tenant/` | ✅ | tenant=self seeded |
| publish (iface + rules + DryRun + YT/IG stubs) | `src/reelforge/publish/` | ✅ | real validation rules |
| agents (13 typed executors) | `src/reelforge/agents/` | ✅ | run in-process via orchestrator |
| control (Job + FSM + orchestrator) | `src/reelforge/control/` | ✅ | resumable, idempotent |
| a2a (cards + serve) | `src/reelforge/a2a/` | ✅ | card-only now; SDK wiring = Phase 1 |
| cli (bootstrap/job/serve/config/resume) | `src/reelforge/cli/` | ✅ | |
| tests (19: unit+integration+e2e) | `tests/` | ✅ | all green |
| docs + skills (durable artifacts) | `docs/`, `.claude/skills/` | ✅ | this file + AGENTS.md |

**Phase 0 acceptance:** ✅ `uv run reelforge job create --source tests/golden/sample.mp4 --dry-run`
→ COMPLETED, 2 reels scored, dry-run published to YT+IG; `serve` exposes a valid
v1.0 agent card; `uv run pytest` = 19 passed.

## Phase 1 — Real ingestion + transcription (local) 🚧

| Component | Status | Notes |
|---|---|---|
| **1.1** real `ASRProvider` `faster-whisper` (CPU int8, no torch) | ✅ | transcripts real speech; `config/local.toml asr=faster-whisper` |
| **1.1** ingestion extracts REAL audio (ffmpeg 16k mono) | ✅ | feeds ASR/audio_events; falls back to placeholder if no ffmpeg |
| **1.1** decouple `providers.dryrun_all` from `safety.dry_run` | ✅ | real providers can run with dry-run publish |
| **1.1** speech sample + tests (unit + integration) | ✅ | 21 tests green |
| **1.2** `DiarizationProvider` `pyannote` (community-1, CC-BY-4.0) | ✅ | torch+pyannote; HF-gated; graceful single-speaker fallback |
| **1.2** speaker turns → transcript segments (midpoint overlap) | ✅ | multi-speaker podcasts labelled correctly |
| **1.2** tests (fallback + speaker assignment) | ✅ | 48 passed, 1 skipped |
| **1.3** `AudioEventsProvider` `opensmile` | ⬜ | energy/laughs/emphasis (low priority) |

## Phase 2 — Vision + segmentation + active-speaker 🚧

| Component | Status | Notes |
|---|---|---|
| **2.1** real `VisionProvider` `opencv` (shot detection) | ✅ | histogram-diff cuts -> scenes |
| **2.1** real `ActiveSpeakerProvider` `opencv` (face tracking) | ✅ | Haar face track -> reframe hint (no torch); graceful center default if no face |
| **2.1** tests (vision segments + active-speaker reframe in [0,1]) | ✅ | 24 tests green |
| **2.2** TalkNet-ASD true face↔voice sync (needs torch) | ⬜ | GPU box; opencv path is the laptop fallback |
| **2.3** safe-zone geometry (clamp crop so full face bbox stays in 9:16) | ✅ | render/safe_zone.py + active-speaker wired |

## Phase 3 — Local/hosted LLM (copywriting) 🚧

| Component | Status | Notes |
|---|---|---|
| **3.1** `LLMProvider` `openai_compat` (Ollama/Groq/OpenRouter/OpenAI) | ✅ | `complete/complete_json/embed`; max_retries=0 (fail fast) |
| **3.1** LLM hook polish in clip_discovery | ✅ | graceful fallback to raw line |
| **3.1** LLM title + hashtags copywriting at publish | ✅ | `publish/copywriting.py`; heuristic fallback |
| **3.1** tests (LLM skip-if-unreachable + fallback) | ✅ | 26 passed, 1 skipped (no backend) |
| **3.2** LLM virality enrichment (batched judgment; blends score + reason + risk) | ✅ | graceful fallback to pure heuristic |
| **3.3** embedding-based topic affinity (channel_profile) | ⬜ | needs retention data to matter (Phase 6) |

## Phase 4 — Composition + thumbnail (real render) 🚧

| Component | Status | Notes |
|---|---|---|
| **4.1** real ffmpeg reel render (crop 9:16 + captions/hook/CTA + -14 LUFS) | ✅ | `src/reelforge/render/` — overlay PNGs via Pillow (this ffmpeg lacks libass/drawtext) |
| **4.1** real thumbnail (frame extract) | ✅ | Flux thumb deferred to Phase 8 |
| **4.1** render tests (valid 1080x1920 mp4, LUFS measured) | ✅ | 22 tests green |
| **4.2** word-karaoke captions (needs libass-enabled ffmpeg) | ⬜ | current = phrase-level; swap when ffmpeg rebuilt |
| **4.3** Flux.1-schnell B-roll + subject-locked thumbnails | ⬜ | diffusion; GPU-leaning — Phase 8 |
| safety-zone caption validator (no face/UI overlap) | ⬜ | — |

## Phase 5 — Publishing (real, gated) 🚧

| Component | Status | Notes |
|---|---|---|
| **5.1** real `YouTubePublisher` (resumable videos.insert + thumbnails + quota) | ✅ | `reelforge auth youtube --client-secrets ...` activates; credential-gated |
| **5.1** OAuth: consent flow + encrypted token store + auto-refresh | ✅ | AES-GCM at rest; naive-UTC expiry for google-auth |
| **5.1** tests (crypto, gating, mocked upload + quota) | ✅ | 31 passed, 1 skipped |
| **5.2** real `InstagramPublisher` (2-step Reels; Meta Graph) | ✅ | `reelforge auth instagram --token ... --ig-user-id ... --approved`; App-Review-gated |
| **5.2** tests (mocked 2-step, gating, public-URL) | ✅ | 34 passed, 1 skipped |
| **5.3** SafetyGate: cadence / duplicate / min-gap / banned-text before real publish | ✅ | posts ledger + 6 tests |
| **5.4** HITL review UI + cadence dashboard | ⬜ | SaaS UI (Phase 7) |

## Phase 6 — Retention feedback loop + channel learning ⬜
YouTube Analytics retention ingest · alignment · channel_profile learning.

## Phase 7 — SaaS hardening + scale ⬜
Postgres · S3/R2 AssetStore · Redis+Celery · multi-tenant UI · per-tenant config · cost/rate dashboards.

## Phase 8 — Future media ⬜
CosyVoice2 voiceover · LTX-Video filler · subject-locked Flux LoRA thumbnails (behind feature flags).

---

**Last updated:** Phase 1.2 complete — real speaker diarization (pyannote community-1,
torch). Brings in torch as a dependency; HF-gated (HF_TOKEN) with graceful single-speaker
fallback. Multi-speaker podcasts now get correct speaker labels via turn→segment mapping.
48 tests green, 1 skipped. **All core capabilities are now real**: ASR, diarization, vision,
active-speaker, LLM copy + virality, render, YouTube + Instagram publish (safety-gated).
To activate diarization: set `HF_TOKEN` (accept terms at huggingface.co/pyannote/
speaker-diarization-community-1). Live-publish paths remain unverified vs real APIs.
Next: Phase 1.3 audio-events, Phase 6 retention loop (needs OAuth), or **real verification**.
