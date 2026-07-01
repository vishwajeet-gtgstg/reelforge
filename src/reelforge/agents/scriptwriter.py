"""Scriptwriter agent: trend signals + channel profile -> a short-form Script.

Uses the LLMProvider (complete_json) when available; falls back to a heuristic script
built from the top rising hook (so the pipeline runs with DryRunLLM or no backend).
"""

from __future__ import annotations

from reelforge.agents.base import Agent, StepContext
from reelforge.core.types import ChannelProfile, Script, TrendReport

_SCHEMA = {
    "type": "object",
    "properties": {
        "hook": {"type": "string"}, "beats": {"type": "array", "items": {"type": "string"}},
        "cta": {"type": "string"}, "shot_prompts": {"type": "array", "items": {"type": "string"}},
        "hashtags": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["hook", "beats", "cta"],
}


class ScriptwriterAgent(Agent):
    """Turn trend signals into a punchy hook + body beats + CTA + shot directions."""

    name = "scriptwriter"
    skills = [{"id": "write-script", "name": "Write Script",
               "description": "Generate a short-form script from trends."}]

    def run(self, ctx: StepContext, trend: TrendReport, prefs, profile: ChannelProfile) -> Script:
        from reelforge.providers.base import Capability

        llm = ctx.registry.get(Capability.LLM)
        niche = trend.niche or getattr(prefs, "niche", "") or "your niche"
        language = getattr(prefs, "language", "en")
        hook_seed = (trend.rising_hooks[0] if trend.rising_hooks else
                     f"The one thing about {niche} nobody tells you")
        script = None
        if llm.meta.name != "dryrun":
            script = _llm_script(llm, niche, language, hook_seed, trend)
        if script is None:
            script = _heuristic_script(niche, language, hook_seed, trend)
        return script


def _llm_script(llm, niche, language, hook_seed, trend: TrendReport) -> Script | None:
    try:
        d = llm.complete_json(
            "You write viral short-form scripts. Keep it punchy, curiosity-driven, <=60s spoken. "
            "Return ONLY JSON.",
            f"Niche: {niche}\nLanguage: {language}\nSeed hook idea: {hook_seed}\n"
            f"Trending formats: {', '.join(trend.trending_formats[:3])}\n"
            f'JSON: {{"hook":"...","beats":["..."],"cta":"...","shot_prompts":["..."],"hashtags":["..."]}}',
            json_schema=_SCHEMA,
        )
    except Exception:  # noqa: BLE001
        return None
    beats = [str(b) for b in d.get("beats", [])][:5]
    if not beats:
        return None
    hook = str(d.get("hook", hook_seed))[:140]
    cta = str(d.get("cta", "Follow for more."))[:120]
    shots = [str(s) for s in d.get("shot_prompts", [])][:len(beats)] or [f"b-roll: {b[:40]}" for b in beats]
    tags = [str(t).lstrip("#").lower() for t in d.get("hashtags", [])][:8] or ["reels", "viral", niche.split()[0].lower()]
    full = hook + " " + " ".join(beats) + " " + cta
    return Script(title=hook[:60], language=language, niche=niche, hook=hook, body_sections=beats,
                  cta=cta, full_text=full, target_duration_ms=45_000, shot_prompts=shots, hashtags=tags)


def _heuristic_script(niche, language, hook_seed, trend: TrendReport) -> Script:
    beats = [
        f"Here's the part most people miss about {niche}.",
        "It comes down to one simple principle — and a quick example.",
        "Do this consistently and the results compound faster than you'd expect.",
    ]
    cta = "Follow for one tip like this every day."
    shots = [f"b-roll: {niche} concept visual", "b-roll: before/after contrast", "b-roll: result payoff"]
    tags = ["reels", "viral", niche.split()[0].lower() if niche else "shorts"]
    full = f"{hook_seed} " + " ".join(beats) + " " + cta
    return Script(title=hook_seed[:60], language=language, niche=niche, hook=hook_seed,
                  body_sections=beats, cta=cta, full_text=full, target_duration_ms=45_000,
                  shot_prompts=shots, hashtags=tags)
