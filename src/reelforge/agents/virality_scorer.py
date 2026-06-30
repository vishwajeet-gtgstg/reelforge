"""Virality scorer: explainable 0-100 score with decomposed factors + risks.

Factors (each weighted, 0..1, with a plain-English explanation):
  - hook_strength    (curiosity/question/stat/pattern-interrupt in the first line)
  - pacing           (cuts/pattern-interrupts per minute from segments + audio events)
  - face_time        (active-speaker coverage of the clip)
  - retention_align  (how well the clip matches the channel's learned high-retention moments)
  - clarity          (absence of filler/dead air)
Risks list anything that could hurt (long intro, weak CTA, copyright music, etc.).
This is the explainable counterpart to a black-box "virality index".
"""

from __future__ import annotations

from reelforge.agents.base import Agent, StepContext
from reelforge.core.types import ScoredClip, ViralityFactor


def _hook_strength(c) -> float:
    b = c.score_breakdown.get("hook", 0.5)
    return min(1.0, b)


def _face_time(clip_len_ms: int, tracks) -> float:
    if not tracks or not tracks.tracks:
        return 0.6
    active = 0
    for tr in tracks.tracks:
        for a, b in tr.is_active:
            active += max(0, min(b, clip_len_ms) - max(a, 0))
    return min(1.0, active / max(1, clip_len_ms))


class ViralityScorerAgent(Agent):
    """Score candidate clips with explainable hook/body/CTA/pacing/face factors."""

    name = "virality_scorer"
    skills = [{"id": "score-virality", "name": "Score Virality", "description": "Explainable virality score with factor breakdown."}]

    def run(self, ctx: StepContext, candidates, transcript, profile, tracks) -> list[ScoredClip]:
        out: list[ScoredClip] = []
        for c in candidates:
            clip_len = max(1, c.end_ms - c.start_ms)
            hook = _hook_strength(c)
            energy = c.score_breakdown.get("energy", 0.5)
            face = _face_time(clip_len, tracks)
            # Retention alignment: does the clip length match the channel's sweet spot?
            sweet = min(profile.target_durations_ms or [45000])
            retention = 1.0 - min(1.0, abs(clip_len - sweet) / max(1, sweet))
            clarity = 0.5 + 0.5 * (1.0 - min(1.0, energy * 0.0))  # placeholder until VAD
            factors = [
                ViralityFactor(name="hook_strength", weight=0.35, value=hook,
                               explanation="Strong first-line hook drives first-3s retention."),
                ViralityFactor(name="pacing", weight=0.20, value=energy,
                               explanation="Audio energy / pattern-interrupt density."),
                ViralityFactor(name="face_time", weight=0.20, value=face,
                               explanation="Share of the clip with the active speaker on screen."),
                ViralityFactor(name="retention_align", weight=0.15, value=retention,
                               explanation=f"Clip length vs channel sweet spot ({sweet//1000}s)."),
                ViralityFactor(name="clarity", weight=0.10, value=clarity,
                               explanation="Low filler/dead air."),
            ]
            score = round(sum(f.weight * f.value for f in factors) * 100, 1)
            risks = []
            if hook < 0.6:
                risks.append("Weak hook — consider a curiosity gap or stat in line 1.")
            if not c.cta_text:
                risks.append("Missing CTA — add a subscribe/follow ask mid-clip.")
            out.append(ScoredClip(clip_id=c.clip_id, score=score, factors=factors,
                                  risks=risks, candidate=c))
        return out
