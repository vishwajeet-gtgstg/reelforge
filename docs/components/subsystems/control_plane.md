# Subsystem: Control Plane

**Files:** `src/reelforge/control/` (`job.py`, `fsm`, `store.py`, `orchestrator.py`)

The orchestrator is the single coordinator. Job = canonical state object (persisted
as JSON per row in `data/db`). FSM states: SUBMITTED → VALIDATING → INGESTING →
TRANSCRIBING → TRACKING_SPEAKERS → SEGMENTING → DISCOVERING → SCORING → SELECTING →
AWAITING_REVIEW → COMPOSING → THUMBNAILING → PUBLISHING → COMPLETED (+ SCHEDULED;
branches FAILED/REJECTED/CANCELED/INPUT_REQUIRED).

- **Resumability:** `step_cursor.completed_steps[]`; resume skips completed steps.
- **Idempotency:** CreateVideo dedupes by `idempotency_key`; publish keyed per (reel,platform).
- **Task queue:** asyncio/SQLite now (zero extra services); `TaskQueue` interface → Redis+Celery/SQS later.
- **Push outbox:** `push_outbox` table, at-least-once, consumers idempotent by `task.id`.
- **Retries:** exponential+jitter (network), fixed-delay (quota), none for AUTH/REJECTED/non-retriable.
- **M3 guardrails:** `max_concurrent_jobs=2`, `big_slots=1` (no two heavy models at once),
  `disk_watermark_gb=20`, per-Job wall-clock + cost ceiling.

Scaling: orchestrator is stateless given Job-in-DB → run N behind a load balancer with
row-locking (`BEGIN IMMEDIATE` SQLite → `SELECT FOR UPDATE` Postgres).
