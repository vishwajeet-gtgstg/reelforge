# Component Specs Index

One file per atomic component. Each follows [`_TEMPLATE.md`](_TEMPLATE.md) with
YAML front-matter (machine-parseable) so `reelforge:resume` can drive off them.
Status mirrors [`../../BUILD_BOARD.md`](../../BUILD_BOARD.md).

## Agents (`agents/`) — all ✅ Phase 0 (in-process; A2A executors Phase 1+)

| Agent | Skill id | Status | Spec |
|---|---|---|---|
| orchestrator | orchestrate-video-job | ✅ | [orchestrator.md](agents/orchestrator.md) |
| ingestion | ingest-video | ✅ | [ingestion.md](agents/ingestion.md) |
| transcription | transcribe-audio | ✅ | [transcription.md](agents/transcription.md) |
| active_speaker | analyze-active-speaker | ✅ | [active_speaker.md](agents/active_speaker.md) |
| segmentation | segment-scenes | ✅ | [segmentation.md](agents/segmentation.md) |
| clip_discovery | discover-clips | ✅ | [clip_discovery.md](agents/clip_discovery.md) |
| virality_scorer | score-virality | ✅ | [virality_scorer.md](agents/virality_scorer.md) |
| reel_composition | compose-reel | ✅ | [reel_composition.md](agents/reel_composition.md) |
| thumbnail | make-thumbnail | ✅ | [thumbnail.md](agents/thumbnail.md) |
| review_gateway | request-review | ✅ | [review_gateway.md](agents/review_gateway.md) |
| publishing_youtube | publish-youtube | ✅ stub | [publishing_youtube.md](agents/publishing_youtube.md) |
| publishing_instagram | publish-instagram | ✅ stub | [publishing_instagram.md](agents/publishing_instagram.md) |
| retention_analytics | ingest-retention | ✅ | [retention_analytics.md](agents/retention_analytics.md) |
| channel_profile | update-profile / read-profile | ✅ | [channel_profile.md](agents/channel_profile.md) |

## Providers (`providers/`) — DryRun ✅; real impls land per phase

See [providers/README.md](providers/README.md) for the capability→provider table
(default, swap path, license). Each real provider gets its own spec when built.

## Subsystems (`subsystems/`)

| Subsystem | Spec |
|---|---|
| control plane (Job FSM, orchestrator, queue) | [subsystems/control_plane.md](subsystems/control_plane.md) |
| data plane (asset store) | [subsystems/data_plane.md](subsystems/data_plane.md) |
| provider registry (plug-and-play, license-gating) | [subsystems/provider_registry.md](subsystems/provider_registry.md) |
| multi-tenant + OAuth crypto | [subsystems/multi_tenant.md](subsystems/multi_tenant.md) |
| publishing (adapters, templating, scheduling) | [subsystems/publishing.md](subsystems/publishing.md) |
| safety / policy gating | [subsystems/safety.md](subsystems/safety.md) |
| legal / model licensing | [subsystems/legal.md](subsystems/legal.md) |
| observability | [subsystems/observability.md](subsystems/observability.md) |
| A2A transport | [subsystems/a2a.md](subsystems/a2a.md) |
| render (ffmpeg reel composition) | [subsystems/render.md](subsystems/render.md) |
