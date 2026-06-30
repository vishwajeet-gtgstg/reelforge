---
name: reelforge-resume
description: Cold-start into the ReelForge project correctly. Read AGENTS.md, read BUILD_BOARD.md, find the next todo/in-progress component, read its spec, report status, and propose the next concrete action. Use this whenever resuming ReelForge work in a fresh session.
---

# reelforge:resume

Orient and propose the next action. Run from the repo root (`/Users/gtgstg/reelforge`).

## Procedure
1. Read `AGENTS.md` (invariants + pointers) and `docs/architecture.md` (the blueprint).
2. Read `BUILD_BOARD.md` — note the current phase and the first `todo`/`in-progress` component.
3. Open that component's spec under `docs/components/<kind>/<id>.md` (agents/providers/subsystems).
   Read its Purpose, Contract, Dependencies, Edge Cases, Build Steps, Acceptance Tests.
4. Check ground truth: `uv run pytest -q` (is it green?) and, if relevant, `git status`.
5. Report: current phase, what's done, the next component, its contract, and any blockers.
6. Propose the single next action (e.g. "implement faster-whisper ASRProvider" or
   "fix failing test X") and wait for the go-ahead, OR proceed if it's clearly mechanical.

## Invariants to honor
- Dry-run is the default (`REELFORGE__SAFETY__DRY_RUN=true`).
- Never inline media in A2A Parts; never load non-commercial weights; agents are stateless.
- Protect the laptop (M3/16GB): `max_concurrent_jobs=2`, heavy models never overlap.
- Update `BUILD_BOARD.md` after completing a component.
