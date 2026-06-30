---
name: reelforge-add-provider
description: Add or swap a ReelForge capability provider (the plug-and-play seam). Pick a capability, implement its Protocol with the @provider decorator + a ProviderMeta license check, register it in config, write its component doc, and test against the DryRun baseline.
---

# reelforge:add-provider

Make a real/local/cloud provider available for one capability (ASR, Diarization,
ActiveSpeaker, Vision, AudioEvents, LLM, Embedding, ImageGen, TTS, VideoGen).

## Procedure
1. Pick the capability + impl (see `docs/components/providers/README.md` table).
2. Create the class in `src/reelforge/providers/` (or a new module). Implement the
   capability's Protocol method(s) exactly.
3. Decorate with `@provider(ProviderMeta(name=..., capability=Capability.X,
   license=License.Y, tier=Tier.Z, ...))`. **License must be allowed** (Apache/MIT/CC-BY/CC0)
   unless the tenant explicitly opts in — the registry blocks non-commercial weights.
4. Declare any env/secret (`REELFORGE__PROVIDERS__<NAME>__API_KEY`) and document it.
5. Add a one-paragraph spec at `docs/components/providers/<cap>.md` (use `_TEMPLATE.md`).
6. Flip `providers.<cap> = "<name>"` in `config/local.toml` (NOT base/dryrun).
7. Test: `uv run pytest` stays green; add a focused test that calls the provider with a
   tiny input and asserts the output type. Compare against the DryRun baseline.
8. Run a real job with `REELFORGE_PROFILE=local` to confirm the swap end-to-end.

## Caps to set
`cost_usd_per_call_max`, `timeout_seconds`, `max_concurrency` in the meta/registry config.
