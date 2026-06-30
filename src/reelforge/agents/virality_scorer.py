"""Virality scorer: explainable 0-100 score with decomposed factors + risks.

Heuristic factors (each weighted 0..1, with a plain-English explanation):
  - hook_strength    (curiosity/question/stat/pattern-interrupt in the first line)
  - pacing           (audio energy / pattern-interrupt density)
  - face_time        (active-speaker coverage of the clip)
  - retention_align  (clip length vs the channel's sweet-spot duration)
  - clarity          (absence of filler/dead air; placeholder until VAD)

Phase 3.2 adds an optional **LLM judgment** pass: one batched call per job over the top
candidates blends in an LLM viral-potential read + a richer reason and risk. If no LLM is
reachable, scoring stays purely heuristic — every clip still gets an explainable score.
"""

from __future__ import annotations

from reelforge.agents.base import Agent, StepContext
from reelforge.core.logging import get_logger
from reelforge.core.types import ScoredClip, ViralityFactor

log = get_logger("reelforge.agents.virality")

_TOP_K = 6  # bound the LLM prompt to the top-K heuristic candidates


def _hook_strength(c) -> float:
    return min(1.0, c.score_breakdown.get("hook", 0.5))


def _face_time(clip_len_ms: int, tracks) -> float:
    if not tracks or not tracks.tracks:
        return 0.6
    active = 0
    for tr in tracks.tracks:
        for a, b in tr.is_active:
            active += max(0, min(b, clip_len_ms) - max(a, 0))
    return min(1.0, active / max(1, clip_len_ms))


def _heuristic(c, profile, tracks) -> tuple[list[ViralityFactor], float]:
    clip_len = max(1, c.end_ms - c.start_ms)
    hook = _hook_strength(c)
    energy = c.score_breakdown.get("energy", 0.5)
    face = _face_time(clip_len, tracks)
    sweet = min(profile.target_durations_ms or [45000])
    retention = 1.0 - min(1.0, abs(clip_len - sweet) / max(1, sweet))
    clarity = 0.5 + 0.5 * (1.0 - min(1.0, energy * 0.0))
    factors = [
        ViralityFactor(name="hook_strength", weight=0.35, value=hook,
                       explanation="Strong first-line hook drives first-3s retention."),
        ViralityFactor(name="pacing", weight=0.20, value=energy,
                       explanation="Audio energy / pattern-interrupt density."),
        ViralityFactor(name="face_time", weight=0.20, value=face,
                       explanation="Share of the clip with the active speaker on screen."),
        ViralityFactor(name="retention_align", weight=0.15, value=retention,
                       explanation=f"Clip length vs channel sweet spot ({sweet//1000}s)."),
        ViralityFactor(name="clarity", weight=0.10, value=clarity, explanation="Low filler/dead air."),
    ]
    return factors, sum(f.weight * f.value for f in factors)


def _llm_judge(llm, picks) -> dict:
    """One batched LLM call -> {clip_id: {score, reason, risk}}. Empty on any failure."""
    if not picks:
        return {}
    items = "\n".join(
        f"{i+1}. clip_id={c.clip_id} | hook: {c.hook_text} | body: {c.body_text[:120]}"
        for i, c in enumerate(picks)
    )
    schema = {
        "type": "object",
        "properties": {"items": {"type": "array", "items": {"type": "object",
            "properties": {"clip_id": {"type": "string"}, "score": {"type": "number"},
                           "reason": {"type": "string"}, "risk": {"type": "string"}}}}},
    }
    try:
        data = llm.complete_json(
            "You are a short-form virality analyst. For each clip, rate viral potential "
            "0-100 and give ONE short reason + ONE concrete risk. Return ONLY JSON.",
            f"Clips:\n{items}\n\nJSON: {{\"items\":[{{\"clip_id\":\"...\",\"score\":0,\"reason\":\"...\",\"risk\":\"...\"}}]}}",
            json_schema=schema,
        )
    except Exception as e:  # noqa: BLE001  (no LLM / bad JSON -> skip enrichment)
        log.debug("virality.llm_skip", error=str(e))
        return {}
    out = {}
    for it in data.get("items", []):
        cid = it.get("clip_id")
        try:
            out[cid] = {
                "score": max(0.0, min(100.0, float(it.get("score", 50)))),
                "reason": str(it.get("reason", ""))[:200],
                "risk": str(it.get("risk", ""))[:200],
            }
        except (TypeError, ValueError):
            continue
    return out


class ViralityScorerAgent(Agent):
    """Score candidate clips with explainable hook/body/CTA/pacing/face factors."""

    name = "virality_scorer"
    skills = [{"id": "score-virality", "name": "Score Virality", "description": "Explainable virality score with factor breakdown."}]

    def run(self, ctx: StepContext, candidates, transcript, profile, tracks) -> list[ScoredClip]:
        from reelforge.providers.base import Capability

        # Heuristic pass (always runs).
        base: list[tuple] = []
        for c in candidates:
            factors, h = _heuristic(c, profile, tracks)
            risks = []
            if _hook_strength(c) < 0.6:
                risks.append("Weak hook — consider a curiosity gap or stat in line 1.")
            if not c.cta_text:
                risks.append("Missing CTA — add a subscribe/follow ask mid-clip.")
            base.append((c, factors, h, risks))

        # Optional LLM enrichment over the top-K heuristic picks (one batched call).
        top = [b[0] for b in sorted(base, key=lambda b: b[2], reverse=True)[:_TOP_K]]
        judged = {}
        if candidates:
            try:
                llm = ctx.registry.get(Capability.LLM)
                judged = _llm_judge(llm, top) if llm.meta.name != "dryrun" else {}
            except Exception:  # noqa: BLE001
                judged = {}
        if judged:
            log.info("virality.llm_enriched", judged=len(judged), top=len(top))

        out: list[ScoredClip] = []
        for c, factors, h, risks in base:
            score = round(h * 100, 1)
            j = judged.get(c.clip_id)
            if j:
                # Blend: 70% heuristic, 30% LLM; add an informational factor + reason/risk.
                score = round(0.7 * (h * 100) + 0.3 * j["score"], 1)
                factors.append(ViralityFactor(
                    name="llm_judgment", weight=0.0, value=j["score"] / 100,
                    explanation=f"LLM: {j['reason']}",
                ))
                if j["reason"]:
                    risks.append(f"LLM upside: {j['reason']}")
                if j["risk"]:
                    risks.append(f"LLM risk: {j['risk']}")
            out.append(ScoredClip(clip_id=c.clip_id, score=score, factors=factors,
                                  risks=risks, candidate=c))
        return out
