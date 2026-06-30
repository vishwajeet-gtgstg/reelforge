---
id: review-gateway
kind: agent
status: done
phase: 0
depends_on: [safety]
contract: {input: [ScoredClip, targets], output: ReviewDecision}
acceptance_tests: [tests/integration/test_pipeline.py]
---

# Review Gateway

## Purpose
Human-in-the-loop approval + policy/safety gate before ANY real publish. In dry-run
(or `auto_publish` + safety green) it auto-approves; otherwise the orchestrator parks
the Job in `INPUT_REQUIRED` until a human approves/edits.

## Edge Cases
1. HITL bypass accidents → dry-run is default; `auto_publish` needs an explicit per-Job flag + green gate.
2. Review fatigue → batch UI + low-risk auto-approve when the tenant opts in.
3. Policy fail (copyright/banned text/cadence) → REJECTED or back to COMPOSE, never publish.
4. Partial failure mid-DAG → resume from `step_cursor`; no re-do of completed steps.

## Build / Acceptance
Phase 5 adds copyright-audio fingerprint + banned-text + cadence checks. DryRun covers Phase 0.
