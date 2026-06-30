---
name: reelforge-run-pipeline
description: Execute the ReelForge pipeline end-to-end (dry-run by default). Ensure uv sync, select the config profile, create+process a job against a source video, stream Job state, present the review gate if paused, and print reel artifacts + publish state + cost.
---

# reelforge:run-pipeline

Run a Job from source video to published (or dry-run) reels.

## Procedure
1. From repo root: `uv sync --extra dev` (and `--extra serve` if serving).
2. Ensure the account exists: `uv run reelforge bootstrap --self` (idempotent).
3. Pick the profile (default `dryrun`):
   - dry-run (Phase 0): no env needed.
   - real/local: `export REELFORGE_PROFILE=local` after providers are wired.
4. Run: `uv run reelforge job create --source <path.mp4> [--dry-run] [--platforms youtube,instagram] [--max 3]`.
5. Watch the streamed Job state (`ingesting → … → completed`). On `INPUT_REQUIRED`, present
   the selected clips/scores for human review (HITL gate), then approve/edits.
6. On completion: read the printed Reels table (scores, durations) + Publish state.
   In dry-run, payloads are under `data/fileserver_public/dryrun/`.
7. Inspect a job: `uv run reelforge job show <job_id>` (full JSON) or `job list`.

## Safety
Dry-run writes zero real API calls. Real publish requires `--auto-publish` AND a green
safety gate AND approved OAuth connections (Phase 5). Never force real posting silently.
