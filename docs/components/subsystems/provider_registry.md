# Subsystem: Provider Registry

**Files:** `src/reelforge/providers/` (`base.py`, `registry.py`, `dryrun.py`)

Plug-and-play seam. One `Protocol` per capability; impls register via `@provider(meta)`.
`config/base.toml::[providers.<cap>] default = "name"`. Agents declare `required_capabilities`;
the orchestrator confirms a healthy provider before delegating.

- **License-gating:** refuses non-commercial weights unless the tenant opts in.
  Default-allowed: Apache-2.0 / MIT / CC-BY-4.0 / CC0. **Blocked by default:**
  pyannote-3.1, XTTS-v2, F5-TTS, Flux-dev (see [legal.md](legal.md)).
- **Tiered graceful degradation:** if the default is unhealthy/unavailable, auto-fall to
  the next tier (local → cloud → paid) and log. ASD→face-only, Whisper→Deepgram, etc.
- **DryRun impl** per capability = Phase 0 default (no network/models/posts).
- **`force_dryrun`** invariant: when `safety.dry_run=true`, every capability returns DryRun.
- **Versioning:** provider `version` is part of every `dedupe_key` (upgrade → re-run).
- **Health:** `registry.health()` pings each provider at startup.
- **Caps:** per-provider `cost_usd_per_call_max`, `timeout_seconds`, `max_concurrency`;
  LLM honors LiteLLM `Router max_budget`.
