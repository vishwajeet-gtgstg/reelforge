# ReelForge

> An A2A-protocol multi-agent engine that turns long videos into viral short-form
> reels and auto-publishes to **YouTube (incl. Shorts)** and **Instagram (Reels)** —
> open-source-first, plug-and-play, multi-tenant SaaS-ready.

ReelForge ingests a long video, finds the highest-retention / highest-virality
moments, renders multiple 9:16 reels (captions, B-roll, hooks, CTAs), scores each
with **explainable** virality factors, learns a per-channel style profile from
retention + feedback data, and publishes across platforms — all orchestrated by a
fleet of communicating agents built on Google's **Agent2Agent (A2A)** protocol.

## Status — Phase 0 (skeleton + dry-run)

Phase 0 ships a runnable skeleton: the entire pipeline executes end-to-end against
**DryRun** providers and stub agents (no real posts, no heavy models, no laptop
risk). Real capability is layered in per phase — see `BUILD_BOARD.md` and
`docs/architecture.md`.

## First-time orientation

**Read [`AGENTS.md`](AGENTS.md).** It is the master manifest and the single
entrypoint for any human or agent. Then check [`BUILD_BOARD.md`](BUILD_BOARD.md)
for what is done / in-progress / next.

## Quick start

```bash
# 1) Create a Python 3.12 env and install (light deps only)
uv sync                 # or: uv sync --extra serve --extra dev

# 2) Seed your own account (tenant=self) for testing
cp .env.example .env    # then edit .env (MASTER_KEY etc.)
uv run reelforge bootstrap --self

# 3) Run the pipeline end-to-end, DRY-RUN (no posts, no heavy models)
uv run reelforge job create --source ./tests/golden/sample.mp4 --dry-run

# 4) (Optional) Serve an agent as a real A2A process
uv run reelforge serve orchestrator --port 7000
curl -s http://localhost:7000/.well-known/agent-card.json
```

## Project layout

| Path | Purpose |
|---|---|
| `AGENTS.md` | Master manifest — read first |
| `BUILD_BOARD.md` | Live status board (component · phase · status) |
| `docs/architecture.md` | Full blueprint |
| `docs/components/` | **One atomic spec per agent / provider / subsystem** |
| `docs/contracts/` | JSON schemas (job, manifest, agent-card, clip) |
| `docs/runbooks/` | Ops recipes (oauth, app-review, ngrok-dev, ollama) |
| `src/reelforge/` | Source: `core data providers tenant publish agents control a2a cli` |
| `config/` | `base.toml` · `local.toml` (M3) · `dryrun.toml` (Phase 0) |
| `.claude/skills/` | `reelforge:*` project skills (resume / build / run / add-provider / serve / publish-dryrun) |

## How work is organized (resumable)

Any future Claude session cold-starts with the **`reelforge:resume`** skill: read
`AGENTS.md` → read `BUILD_BOARD.md` → find the next `todo`/`in-progress` component
→ read its spec under `docs/components/` → continue. The repo *is* the spec.

## License

Apache-2.0. Model-weight licenses are enforced separately by the provider registry
(only Apache-2.0 / CC-BY / CC0 by default); see `docs/components/subsystems/legal.md`.
