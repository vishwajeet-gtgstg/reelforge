# Subsystem: Observability

**Files:** `src/reelforge/core/logging.py` (+ hooks across all planes)

- **Structured logs (structlog):** JSON or pretty console. Every line carries
  `{tenant_id, job_id, step, agent, provider, cost_usd, duration_ms}` via contextvars
  (`bind_job`) so the A2A hop chain is traceable end-to-end.
- **Tracing (Phase 5+):** OpenTelemetry spans across orchestrator → agent → provider.
- **Metrics:** jobs/min, step p95, provider cost/h, quota burn → Prometheus (Phase 7).
- **Cost ledger:** per-Job `cost_accrued{usd_estimate, tokens, model_calls}` for billing
  and the per-Job cost ceiling (`control.job_cost_ceiling_usd`).
- **Quota ledger:** per-platform audit of every unit-consuming call.
