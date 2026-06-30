# ADR 0001 — Single src-layout package (not uv workspace members) for Phase 0

**Status:** Accepted (Phase 0). Revisit in Phase 7.

**Context.** The original plan described ~9 `uv` workspace members
(`reelforge-core`, `-a2a`, `-providers`, …). That maximizes modularity but multiplies
boilerplate (a `pyproject.toml` per member, cross-dep wiring) for a Phase 0 where one
person/agent is building everything and must get it green fast on a 16GB laptop.

**Decision.** Ship a single `reelforge` package under `src/` with clear **subpackages**
(`core data providers tenant publish agents control a2a cli`). Internal boundaries are
enforced by import paths and the component specs, not by packaging.

**Consequences.** One `uv sync`, one venv (no dependency fragmentation on 16GB), one
install. The split into workspace members remains a mechanical Phase 7 refactor — the
subpackages already map 1:1 to the planned members. No public API change required.
