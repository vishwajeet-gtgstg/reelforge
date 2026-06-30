# AGENTS.md — Master Manifest

> **Read this first.** This is the single entrypoint for any human or AI agent working
> on ReelForge. It is a MAP, not the content — follow the pointers.

## Mission

ReelForge is an **A2A-protocol multi-agent engine** that turns long videos into viral
short-form reels and auto-publishes to **YouTube (incl. Shorts)** and **Instagram
(Reels)**. Open-source-first, plug-and-play providers, multi-tenant SaaS-ready,
explainable virality scoring, and a retention-learning feedback loop. Goal: a better
ecosystem than the reference product (QuikReel).

## Where things are

| Want | Go |
|---|---|
| The big picture / blueprint | [`docs/architecture.md`](docs/architecture.md) |
| What's done / next | [`BUILD_BOARD.md`](BUILD_BOARD.md) |
| One component's spec (purpose, contract, edge cases, build steps) | [`docs/components/`](docs/components/) |
| Data contracts (JSON schemas) | [`docs/contracts/`](docs/contracts/) |
| Ops recipes (OAuth, App Review, ngrok, ollama) | [`docs/runbooks/`](docs/runbooks/) |
| Source code | [`src/reelforge/`](src/reelforge/) (`core data providers tenant publish agents control a2a cli`) |
| Config profiles | [`config/`](config/) (`base.toml`, `dryrun.toml`, `local.toml`) |
| Resume/operate the project | `.claude/skills/` → `reelforge:resume`, `reelforge:run-pipeline`, … |

## Current phase

**Phase 0 — skeleton + dry-run.** ✅ DONE. The entire pipeline runs end-to-end against
DryRun providers (no models, no posts, no laptop risk). See `BUILD_BOARD.md` for the
phase plan; Phase 1+ layer in real capability one provider at a time.

## How to run (start here)

```bash
uv sync --extra dev
uv run reelforge bootstrap --self
uv run reelforge job create --source tests/golden/sample.mp4 --dry-run
uv run pytest                       # 19 tests, all green in Phase 0
```

To go real, flip one capability at a time in `config/local.toml` after its provider is
implemented (`reelforge:add-provider` skill) and run with `REELFORGE_PROFILE=local`.

## Invariants (never violate)

1. **Dry-run is the default.** `REELFORGE__SAFETY__DRY_RUN=true` until you explicitly
   opt out, and even then `auto_publish` requires a per-Job flag + a green safety gate.
2. **Never inline media in A2A Parts.** Anything >256 KiB or any media is a
   `FilePart{uri}` pointing at a content-addressed asset (`asset://` or signed `https://`).
3. **Every externalizing action is idempotent.** CreateVideo dedupes by
   `idempotency_key`; publish is keyed so retries never double-post.
4. **Never load non-commercial model weights by default.** The provider registry
   refuses pyannote-3.1 / XTTS-v2 / F5-TTS / Flux-dev unless the tenant opts in
   (`docs/components/subsystems/legal.md`).
5. **Agents are stateless.** All durable state is the Job (`data/db`) + asset store
   (`data/assets`) + tenant DB. This is what makes the system resumable and scalable.
6. **Protect the laptop.** On M3/16GB: `max_concurrent_jobs=2`, heavy models never
   overlap (`big_slots=1`), disk-watermark pauses ingestion, MPS-with-CPU-fallback.

## Resuming work

Use the **`reelforge:resume`** skill (or just read `BUILD_BOARD.md` → pick the next
`todo`/`in-progress` component → open its `docs/components/<...>/<id>.md`). The repo
*is* the spec — no external context needed.
