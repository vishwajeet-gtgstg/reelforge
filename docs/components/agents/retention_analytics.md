---
id: retention-analytics
kind: agent
status: done
phase: 0
depends_on: [youtube-analytics-api]
contract: {input: RetentionFetchRequest, output: RetentionSnapshot}
acceptance_tests: [tests/unit/test_providers.py::test_retention_snapshot_has_spikes]
---

# Retention Analytics

## Purpose
Pull the YouTube retention curve (`audienceWatchRatio` by `elapsedVideoTimeRatio`) and
**align spike/drop buckets to transcript moments** — the data that tells us WHERE viewers
stay/drop, so future clips target the spike windows. Phase 0 uses a synthetic snapshot
(`dryrun_retention_snapshot`); Phase 6 calls the real YouTube Analytics API.

## Edge Cases
1. 24–72h reporting lag → schedule fetches at +24/48/72h with jitter.
2. Bucketed granularity → align buckets via `elapsed_ratio × duration_ms × transcript timestamps`.
3. Channel-owner OAuth only → only the channel's own data; scope `yt-analytics.readonly`.
4. IG has no retention API → use Feedback + Meta Insights at lower weight in channel_profile.

## Build / Acceptance
Phase 6 wires the real API. DryRun snapshot covers Phase 0.
