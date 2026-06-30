# ReelForge — Architecture

This is the navigable blueprint. For the full normative detail (every name, table,
key, contract, edge case) see the component specs under [`components/`](components/)
and the original master plan. For status, see [`../BUILD_BOARD.md`](../BUILD_BOARD.md).

## 1. What it is

An A2A-protocol multi-agent engine: long video → high-retention/virality clips →
rendered 9:16 reels (captions, B-roll, hooks, CTAs) → explainable virality score →
auto-publish to YouTube (incl. Shorts) + Instagram (Reels) → retention feedback loop
that learns each channel's style. Open-source-first, plug-and-play, multi-tenant.

## 2. System topology

```
                   ┌──────────────────────────────────────────────┐
   CreateVideo ───▶│            ORCHESTRATOR (control plane)      │
                    │  discovers agents via cards; owns Job FSM;  │
                    │  stateless agents; state = Job + DB + assets│
                    └──┬───────┬────────┬──────────┬──────────────┘
            ingestion │       │        │          │  publishing_youtube
        (ffmpeg)      ▼       │        │          │  publishing_instagram
                  transcription │     │          │   (publish layer)
                  (ASR+diar)  │      │          │
                              ▼      ▼          │
                    active_speaker  segmentation│
                    (face↔voice)    (scenes)    │
                              │      │          │
                              ▼      ▼          │
                 channel_profile ◀── clip_discovery ──▶ virality_scorer
                  (biases)             (LLM)            (explainable)
                                          │
                                  reel_composition ──▶ thumbnail
                                          │
                                  review_gateway (HITL + safety gate)
                                          │
                                  ── publish to platforms ──┘
   ASYNC LOOP:  retention_analytics (+24/48/72h) ──▶ channel_profile (learn → bias next)
```

Agents communicate via **A2A** (Agent2Agent): JSON-RPC `SendMessage`/`SendStreamingMessage`,
agent cards at `/.well-known/agent-card.json`, media as `FilePart{uri}` (never inline),
structured data as `DataPart{application/json}`, SSE streaming for interactive stages,
push-notification webhooks for long ones. Phase 0 runs in-process; Phase 1+ runs each
agent as its own A2A process.

## 3. The four planes

- **Control plane** (`control/`) — `Orchestrator`, `Job` + FSM, `JobStore`. The
  orchestrator is the only agent that calls other agents. Idempotent, resumable
  (step cursor + content-addressed dedupe). Local executor now (asyncio/SQLite) →
  Redis+Celery later via the same `TaskQueue` interface.
- **Data plane** (`data/`) — `AssetStore` (content-addressed, tenant-namespaced,
  signed URLs). `LocalAssetStore` now → S3/R2 later, same interface. Media is passed
  by URI between agents, never inlined.
- **Provider plane** (`providers/`) — plug-and-play. One `Protocol` per capability
  (ASR, Diarization, ActiveSpeaker, Vision, AudioEvents, LLM, Embedding, ImageGen,
  TTS, VideoGen). Registry + license-gating + tiered graceful degradation. DryRun
  impl for every capability = Phase 0 default. Flip one line of TOML to go real.
- **Tenant plane** (`tenant/`) — multi-tenant entities, `tenant_id` on every row
  (RLS-ready), encrypted OAuth tokens, bootstrap account (`tenant=self`).

## 4. Pipeline (end-to-end)

`ingest → transcribe(+audio_events) → active_speaker → segment → discover → score →
select → review → compose → thumbnail → publish → COMPLETE`. The feedback loop
(`retention_analytics → channel_profile`) runs async per published post.

See [`components/agents/*.md`](components/agents/) for each stage's contract, and
[`../BUILD_BOARD.md`](../BUILD_BOARD.md) for the build order.

## 5. Edge cases that matter

The full catalog lives in each component spec's "Edge Cases" section. Headliners:
YouTube hidden uploads/day cap + quota; `thumbnails.set` Shorts bug; no end-screens/
cards API; IG needs a PUBLIC downloadable URL; IG 90s/9:16 limits; IG caption has no
links; retention API 24-72h lag + bucketing + channel-owner-only; Hinglish ASR;
diarization HF gating; **non-commercial weights (pyannote-3.1/XTTS-v2/F5-TTS/Flux-dev)
are registry-blocked by default**; active-speaker fails on multi-cam; landscape→9:16
must keep faces in the safe zone; captions must not overlap face/UI chrome; -14 LUFS;
music copyright/Content ID; OAuth refresh mid-job; App Review lead time; automation
cadence to avoid behavior flags; double-post on retry (idempotency); partial-failure
resume; MPS OOM guardrails.

## 6. Scaling path

Stateless agents → multiple per name behind a load balancer; state MUST live in
DB/asset-store/queue (never in-process). SQLite→Postgres, LocalAssetStore→S3/R2,
asyncio→Redis+Celery/SQS — each is a backend swap behind a stable interface. See
[`components/subsystems/observability.md`](components/subsystems/observability.md)
and the Phase 7 board.

## 7. Resumability

`AGENTS.md` → `BUILD_BOARD.md` → next component's `docs/components/<...>/<id>.md`.
The repo *is* the spec. The `reelforge:resume` skill encodes this loop.
