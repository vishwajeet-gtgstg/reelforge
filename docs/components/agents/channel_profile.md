---
id: channel-profile
kind: agent
status: done
phase: 0
depends_on: [retention-analytics, providers:llm, providers:embedding]
contract: {input: [RetentionSnapshot, Feedback], output: ChannelProfile}
acceptance_tests: [tests/integration/test_pipeline.py]
---

# Channel Profile

## Purpose
Learn a per-channel style profile from retention + feedback, and expose it so
`clip_discovery` biases toward what holds THIS channel's audience (hook length,
pacing, target durations, topic affinity, top hooks). This is the learning loop that
makes the system improve per channel over time.

## Edge Cases
1. Cold start (no data) → sensible defaults (2.5s hook, 12 cuts/min, 30/45/60s targets).
2. Steep early drop in retention → shorten the target hook length.
3. Strong tail hold → keep current durations (CTA lands).
4. Conflicting feedback → weight by recency + view count.
5. Version the profile; include `channel_profile_version` in the Job for reproducibility.

## Build / Acceptance
Phase 6 weights many snapshots + like/dislike feedback + top hooks via the LLM.
Phase 0 returns the default profile.
