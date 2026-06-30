---
name: reelforge-build-component
description: Build or extend one atomic ReelForge component (an agent, provider, or subsystem) from its spec. Read the spec, create/extend the module per the layout, implement against its Protocol/contract, write the acceptance test, run it, and update BUILD_BOARD.md.
---

# reelforge:build-component

Build/extend one component, atomically and verifiably.

## Procedure
1. Args: a component id (e.g. `clip-discovery`, `providers:asr`, `subsystem:control_plane`).
2. Read its spec: `docs/components/<kind>/<id>.md`. Note its contract (input/output types),
   dependencies, config keys, edge cases, and acceptance tests.
3. Locate the module: `src/reelforge/<package>/...` (agents → `agents/`, providers → `providers/`,
   subsystems → `control/ data/ tenant/ publish/ a2a/`).
4. Implement against the existing Protocol/contract — reuse `core/types.py` models and the
   `@provider`/`Agent` bases. Honor the spec's edge cases in code.
5. Write/extend the acceptance test under `tests/` (the spec lists it).
6. `uv run pytest -q -k <test>` until green; then `uv run pytest` for the whole suite.
7. Update the component spec's status + Changelog, and flip its row in `BUILD_BOARD.md`.
8. Keep the invariants (AGENTS.md): dry-run default, no inline media, no non-commercial weights,
   stateless agents, M3 guardrails.

## Done when
The component's acceptance test is green and `BUILD_BOARD.md` reflects the new status.
