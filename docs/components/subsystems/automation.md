# AutomationLoop — autonomous daily content engine

> Subsystem: `control/automation.py` · CLI: `reelforge agent run | status | pause | resume | retention-sweep | install-cron`

## Purpose
Runs the autonomous loop: **discover a fresh trend → produce one reel (generate *or* mood-mashup) → publish to BOTH YouTube + Instagram → record + feed back**. Designed safety-first because the user's Meta business was once flagged for "automation": it starts slow, ramps only on clean days, and auto-pauses on failures or any restriction signal.

## Layout
- `src/reelforge/control/automation.py` — `AutomationLoop.run_cycle()` + tunnel helpers.
- `src/reelforge/control/cron.py` — `CronScheduler.install_cron()` (launchd schedule; `dashboard()`).
- `src/reelforge/cli/main.py` — `agent` subcommands.
- State: `posted_trends` + `automation_state` tables in the shared SQLite DB (`tenant/store.py`).
- Config: `[automation]` block (`core/config.py::AutomationSettings`), env-overridable via `REELFORGE__AUTOMATION__*`.

## Contract — one cycle (`run_cycle`)
1. **Kill-switches**: skip if `automation.enabled=false` or persisted `paused=true` (unless `--force`).
2. **Cadence**: skip if today's posts ≥ `current_cadence` (starts `start_cadence_per_day`, ramps to `target_cadence_per_day`).
3. **Spacing**: skip if last post < `min_gap_minutes` ago.
4. **Tunnel** (live only): `_ensure_tunnel()` brings up fileserver + cloudflared, injects `REELFORGE__FILESERVER__PUBLIC_BASE_URL` (IG fetches the video server-side), resets the asset-store singleton.
5. **Pick combo**: rotate pipeline (`alternate`/`mashup`/`generate`) + mood/niche; skip any (pipeline,combo,day) already in `posted_trends` (24h variety dedup).
6. **Jitter**: random ≤ `jitter_minutes` delay before the heavy work (human-like; dry-run skips).
7. **Run job**: `_run_job()` → `create_mood_mashup_job`/`create_generate_job` with `auto_publish=True`, `target_platforms=[youtube,instagram]`, unique `idempotency_key`, then `orchestrator.process()`.
8. **Record**: success → `record_posted_trend`, reset failures, toggle pipeline, maybe ramp; failure → `_record_failure` (increment counter; pause at `pause_after_failures` or immediately on a restriction signal).

## Ramp
`current_cadence` += `cadence_increment` after `ramp_clean_days_required` consecutive clean (no-failure) UTC days, capped at `target_cadence_per_day`. Any failure resets the streak.

## Auto-pause triggers
- `pause_after_failures` consecutive failures, OR
- any error matching `_RESTRICTION_SIGNALS` (`not allowed to advertise`, `signuprequired`, `instagram api error`, `(403)`, auth/token errors…) → immediate pause.
Resume with `reelforge agent resume` (clears the failure counter).

## Scheduler
`install-cron` writes a launchd plist with multiple `StartCalendarInterval` entries (spread hours), then `launchctl bootstrap`s it. Each trigger runs one cycle; the loop's cadence cap bounds total posts/day regardless of trigger frequency. `--uninstall` removes it.

## Feedback loop
`reelforge agent retention-sweep` runs `Orchestrator.run_retention_learning` for completed jobs older than 24h that haven't been learned yet, updating the `ChannelProfile` (which biases future scripts/clip-discovery). Schedule it daily alongside the post cycle.

## Invariants
- Never exceeds `target_cadence_per_day` posts/day/platform (cadence cap + SafetyGate).
- Dry-run is the default (`safety.dry_run=true`) — live requires `dry_run=false` AND `auto_publish=true` in `local.toml`/`.env`.
- All seams (`_run_job`, `_jitter_sleep`, `_ensure_tunnel`) are overridable for tests; no real API/network/subprocess in unit tests.

## Tests
`tests/unit/test_automation.py` — kill-switch, pause, cadence cap, success+rotation+recording, failure escalation, restriction auto-pause, ramp-up.
