---
id: orchestrator
kind: agent
status: done
phase: 0
depends_on: [all other agents, control_plane, data_plane, provider_registry, multi_tenant]
config_keys: [REELFORGE__CONTROL__MAX_CONCURRENT_JOBS, REELFORGE__SAFETY__DRY_RUN]
contract:
  input: docs/contracts/job.schema.json
  output: docs/contracts/job.schema.json
acceptance_tests: [tests/integration/test_pipeline.py::test_dry_run_pipeline_end_to_end]
---

# Orchestrator

## Purpose
The single coordinator. Receives a CreateVideo request, discovers agents via their
cards, drives the pipeline DAG step-by-step, and owns the Job state machine. The only
agent that calls other agents (keeps the DAG linearizable + resumable). Stateless;
durable state is the Job.

## Contract
- Input: `CreateJobRequest{source_path, tenant_id, channel_id, target_platforms, max_per_source, dry_run, idempotency_key}`.
- Output: a progressed `Job` (persisted after every step). Terminal: COMPLETED/SCHEDULED.
- In Phase 0 it calls agent `.run(...)` in-process. Phase 1+ maps each call to an A2A
  `SendMessage`/streaming delegation; the step handlers are transport-agnostic.

## Dependencies
All processing agents + `JobStore` + `TenantStore` + `ProviderRegistry` + `AssetStore`.

## Config
`control.max_concurrent_jobs` (M3 guardrail), `safety.dry_run` (default true).

## Edge Cases
1. Crash mid-step → resume from `step_cursor.completed_steps`; completed content-addressed steps are not re-done.
2. Duplicate create → dedupe by `idempotency_key` (return existing Job).
3. Retry after publish failure → idempotent publish keyed per (reel,platform) so no double-post.
4. `auto_publish` requested but config disallows → `PolicyError` → REJECTED (not silently posting).
5. IG not App-Reviewed → selector falls back to DryRunPublisher (never hard-fail).
6. Heavy step OOM → `big_slots` semaphore prevents overlap; CPU fallback (Phase 1).

## Build Steps
Implemented in Phase 0 (`src/reelforge/control/orchestrator.py`). Verify:
`uv run reelforge job create --source tests/golden/sample.mp4 --dry-run` → COMPLETED.

## Acceptance Tests
`tests/integration/test_pipeline.py` (end-to-end, idempotency, resumability).

## Changelog
- phase 0: in-process orchestration, full FSM, dry-run end-to-end.
