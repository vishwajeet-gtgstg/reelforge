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

## Phase 1 — Real ingestion + transcription (local) ⬜

| Component | Status | Blocked by |
|---|---|---|
| uv env: torch(MPS)/opencv/ffmpeg-python/faster-whisper/pyannote-community-1/opensmile | ⬜ | nothing |
| `ASRProvider` impl `faster-whisper` | ⬜ | env |
| `DiarizationProvider` impl `pyannote-community-1` (HF_TOKEN) | ⬜ | env |
| `AudioEventsProvider` impl `opensmile` | ⬜ | env |
| flip `config/local.toml`: asr/diarization/audio_events | ⬜ | impls |
| docs/components/providers/{asr,diarization,audio_events}.md | ⬜ | — |

## Phase 2 — Vision + segmentation + active-speaker ⬜
opencv+MediaPipe+InsightFace vision provider · TalkNet-ASD active-speaker · reframe safe-zone validator.

## Phase 3 — Clip discovery + virality scoring (local LLM) ⬜
Ollama + Qwen3/DeepSeek via LiteLLM Router · bge-small embeddings · wire LLM into clip_discovery/virality_scorer.

## Phase 4 — Composition + thumbnail (local render + Flux) ⬜
moviepy/ffmpeg render · Flux.1-schnell B-roll/thumb · -14 LUFS · safety-zone caption check.

## Phase 5 — Publishing (real, gated) ⬜
YouTube resumable upload + IG 2-step · OAuth runbook · App Review · cloudflared dev fetch · HITL gate.

## Phase 6 — Retention feedback loop + channel learning ⬜
YouTube Analytics retention ingest · alignment · channel_profile learning.

## Phase 7 — SaaS hardening + scale ⬜
Postgres · S3/R2 AssetStore · Redis+Celery · multi-tenant UI · per-tenant config · cost/rate dashboards.

## Phase 8 — Future media ⬜
CosyVoice2 voiceover · LTX-Video filler · subject-locked Flux LoRA thumbnails (behind feature flags).

---

**Last updated:** Phase 0 complete. Next action: Phase 1 — `reelforge:add-provider` for `asr` (`faster-whisper`).
