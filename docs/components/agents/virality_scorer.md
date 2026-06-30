---
id: virality-scorer
kind: agent
status: done
phase: 0
depends_on: [clip-discovery, transcription, channel-profile, active_speaker]
config_keys: []
contract:
  input: [ClipCandidate, Transcript, ChannelProfile, SpeakerTracks]
  output: docs/contracts/clip.schema.json
acceptance_tests: [tests/integration/test_pipeline.py]
---

# Virality Scorer

## Purpose
Explainable 0–100 virality score per clip, decomposed into weighted factors with
plain-English explanations + a risks list. This is the transparent counterpart to a
black-box "virality index" — every score says *why*.

## Contract
- Input: `ClipCandidate[]`, `Transcript`, `ChannelProfile`, `SpeakerTracks`.
- Output: `ScoredClip[]{clip_id, score(0-100), factors[]{name,weight,value,explanation}, risks[]}`.
- Factors: `hook_strength` (0.35), `pacing` (0.20, audio energy/pattern-interrupts),
  `face_time` (0.20, active-speaker coverage), `retention_align` (0.15, clip length vs
  channel sweet spot), `clarity` (0.10, filler/dead air).

## Dependencies
ClipCandidate signals + SpeakerTracks (face_time) + ChannelProfile (retention_align).

## Edge Cases
1. All-numeric → keep factors even if values are low; never emit an empty `factors[]`.
2. Speaker tracks missing → `face_time` defaults to 0.6 with an explanatory note.
3. Clip length far from sweet spot → `retention_align` falls, surfaced in risks.
4. LLM-based scoring (Phase 3) must stay structured + reproducible; seed the prompt
   with the same factors so scores are comparable across runs.

## Build Steps
`src/reelforge/agents/virality_scorer.py`. Phase 3: optionally let the LLM refine
`explanation` text (keep the numeric weights deterministic).

## Acceptance Tests
e2e: every scored clip has non-empty `factors` and 0 ≤ score ≤ 100.

## Changelog
- phase 0: deterministic weighted-factor scoring.
- phase 3.2: optional LLM judgment pass — one batched call over the top-K heuristic
  candidates blends the score (70% heuristic / 30% LLM) and appends an `llm_judgment`
  factor + reason/risk. Pure heuristic when no LLM is reachable.
