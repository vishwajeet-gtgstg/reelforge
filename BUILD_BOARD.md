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
| **1.3** `AudioEventsProvider` `rms` (ffmpeg→numpy energy + emphasis) | ✅ | dep-free; replaces synthetic DryRun signal in clip discovery |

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
| **4.2** word-karaoke captions (active word highlighted, per-word timing) | ✅ | Pillow PNGs + overlay; caps to phrase-level > 80 words |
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

## Phase 6 — Retention feedback loop + channel learning 🚧

| Component | Status | Notes |
|---|---|---|
| **6.1** retention feedback loop wired end-to-end | ✅ | publish → learn → persist profile → bias next clip discovery |
| **6.1** ChannelProfile persisted (tenant store); read/update data-driven | ✅ | steep early drop → shorter clips; strong tail → longer |
| **6.1** `reelforge retention-learn --job <id>`; synthetic snapshot (no OAuth) | ✅ | real YT Analytics fetch = 6.2 (needs OAuth) |
| **6.1** tests (loop persists + biases next job) | ✅ | 53 passed, 1 skipped |
| **6.2** real YouTube Analytics retention fetch (audienceWatchRatio curve) | ✅ | credential-gated; synthetic fallback; mocked test |
| **6.2** tests (parse Analytics response + fallback) | ✅ | 56 passed, 1 skipped |

## Phase 7 — SaaS hardening + scale ⬜
Postgres · S3/R2 AssetStore · Redis+Celery · multi-tenant UI · per-tenant config · cost/rate dashboards.

## Phase 8 — Future media ⬜
CosyVoice2 voiceover · LTX-Video filler · subject-locked Flux LoRA thumbnails (behind feature flags).

---

## Generation-from-scratch pipeline (hosted APIs: Replicate/fal/Runway/ElevenLabs)

| Phase | Component | Status |
|---|---|---|
| **G0** skeleton + DryRun generate (no spend) | ✅ | AVATAR cap+Protocol+DryRunAvatar; hosted adapter abstraction; GenerateSettings+generate.toml; JobKind.GENERATE+`_process_generate`; 6 agents (trend/script/voice/avatar/broll/compose reusing render_reel); CostLedger; `reelforge generate run` |
| **G0** tests | ✅ | 57 green, 1 skipped (`test_generate_dryrun.py`) |
| **G1** real TTS: macOS `say` (free local) + ElevenLabs (paid/gated) | ✅ | voiced reel via voiceover mux; allow_paid gate |
| **G1** voiceover audio muxed into the reel (loudnorm) | ✅ | real voiced captioned reel, $0 cost |
| **G2** real AVATAR (fal OmniHuman) — VERIFIED LIVE | ✅ | Flux face + ElevenLabs Hindi VO → 9:16 talking-head video (832×1472, 3.9s, 1.07 MB) |
| **G3** real VIDEO_GEN B-roll + full generation_composition | ⬜ | avatar+broll+music, -14 LUFS |
| **G4** real trend research (GDELT free/no-key + Reddit/YouTube gated) | ✅ | agents/trend/; aggregation + curated fallback; audio curated (no API) |
| **G5** webhook resumption + sweeper | ✅ | control/webhooks.py + webhook_server.py; park→resume + receive + sweep; 8 tests |
| **G5** cost dashboard (CLI) | ⬜ | lower priority |
| **G6** curated audio + royalty-free music | ⬜ | |

**Last updated:** Budget pipeline verified — SadTalker avatar ($0.07/reel, 19x cheaper than
OmniHuman) + B-roll image cutaways at beat boundaries + tone parameter (motivational/funny/
educational/shocking) + retention self-improvement (scriptwriter reads channel profile from
YouTube retention data). Full automated generate: `reelforge generate run --niche X
--language hi --tone motivational`. **72 tests green**, 1 skipped. ~$0.07/reel.
YouTube publishing live; Instagram built but gated on Meta App Review.

## Pivot: trending Seedance reels (2026-07-18)

Pivot from trailer-mashup/recap → **original trending reels** (Seedance scenes + narration).
Status: **built + DryRun-verified**; **blocked on fal balance top-up** for the real run.

| Component | Path | Status | Notes |
|---|---|---|---|
| Seedance `VIDEO_GEN` provider | `providers/gen/video_gen_seedance.py` | ✅ | t2v/i2v via fal; endpoint confirmed; registered; `local.toml video_gen=seedance` |
| `scene_video` mode in SceneRenderer | `generate/scene_renderer.py` | ✅ | `scene_visual=video_gen` → Seedance scene + TTS (no avatar); `GeneratePrefs.scene_visual` |
| Brain: hottest-trend → script seed | `control/automation.py` + `orchestrator.py` | ✅ | `ContentDiscoveryAgent` picks hot topic → `generate_prefs.trend_topic` → `TrendResearch` runs on it |
| IG fal-CDN mirror (reliable Meta fetch) | `publish/instagram.py` | ✅ | re-uploads reel to fal CDN before container POST; falls back to tunnel URL |
| Pivot + cadence | `.env CONTENT_MIX=generate`, scene_visual=video_gen | ✅ | launchd 4×/day + cadence 2/day → 2 posts/day once resumed |

**DryRun verified:** `generate_job.created → automation.trend_picked → automation.published` (YT+IG), niche rotates. **76 tests green.**
**BLOCKER:** fal balance exhausted — top up at fal.ai/dashboard/billing, then `reelforge agent resume` + one `agent run --force` seed test before handing to the schedule.

## Streaming: GTA 6 VOD → Shorts (2026-12-05)
| Component | Path | Status | Notes |
|---|---|---|---|
| VOD front door (yt-dlp list/download/sections/idempotent ledgers) | `src/reelforge/stream/vod_source.py` | ✅ | e2e on a real GTA 6 launch VOD |
| Chunked Groq whisper (30-min chunks, offset-corrected word timings) | `src/reelforge/stream/groq_chunks.py` | ✅ | 82 segs / 5 min; exposed + fixed asr_groq extensionless-asset 400 |
| Hype highlight picker (energy+spike-density+EN/HI lexicon+laughter+live markers) | `src/reelforge/stream/highlight_picker.py` | ✅ | unit + live verified; marker windows score ≥0.95 |
| Driver (download→signals→highlights→render→thumb→LLM titles→digest→approval-gated publish) | `scripts/stream_reels.py` | ✅ | e2e exit 0; publish gate chain verified under DRY_RUN |
| Digest + approval gate | `src/reelforge/stream/digest.py` + `approval.py` | ✅ | REVIEW.md + Telegram sendMessage-ONLY (empire poller owns getUpdates) |
| Styled thumbnail card (frame+gradient+hook text) | `src/reelforge/stream/thumbnail_card.py` | ✅ | |
| Live markers + OBS remote (scenes/replay/markers/watch) | `src/reelforge/stream/live_markers.py` + `obs_remote.mjs` + `docs/runbooks/live-obs.md` | ◔ | CLI/syntax verified; needs real OBS (capture-card day) |
| Nightly wrapper (NO scheduler installed — needs user approval) | `scripts/stream_nightly.sh` | ✅ | |
| Telegram `/clip` → Mac tunnel listener | — | ☐ | follow-up; needs durable tunnel during streams |
| Research verdict (Dec 2026) | `docs/components/streaming/SPEC.md` | ✅ | **₹0 stack**: Groq 8h audio/day free + z.ai `glm-4.6v-flash` free vision later; Gemini skipped (India egress gate) |

**e2e proof (2026-12-05):** public GTA 6 launch VOD `xMXp80Cntxw` (5-min section) → 2 clips 1080×1920 (19.5s / 25.6s, aac, −13.8 / −13.2 LUFS, karaoke overlays 11 / 6) + thumbnails + LLM titles + REVIEW.md; publish gate: refused-no-approval → approve → dry-run-would-upload verified, nothing posted; re-run skips via ledger.
**Fixed en route:** `asr_groq` 400 on extensionless content-addressed assets; yt-dlp venv-shadowing (binary pinned to `/opt/homebrew/bin/yt-dlp`); Groq LLM retirement (`local.toml` → `openai/gpt-oss-120b`).
