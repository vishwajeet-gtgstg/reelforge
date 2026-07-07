"""Scriptwriter agent: trend signals + channel profile -> a short-form Script.

Uses the LLMProvider (complete_json) when available; falls back to a heuristic script.
G-RETENTION: reads the channel's learned ChannelProfile (target_durations_ms,
avg_hook_len_ms — updated by the retention loop) and feeds them into the LLM prompt +
heuristic so scripts improve based on where viewers actually stayed/dropped.

Tone parameter (funny/educational/motivational/shocking) shapes the script style.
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
               "description": "Generate a short-form script from trends + retention data."}]

    def run(self, ctx: StepContext, trend: TrendReport, prefs, profile: ChannelProfile) -> Script:
        from reelforge.providers.base import Capability

        llm = ctx.registry.get(Capability.LLM)
        niche = trend.niche or getattr(prefs, "niche", "") or "your niche"
        language = getattr(prefs, "language", "en")
        tone = getattr(prefs, "tone", "engaging")
        hook_seed = (trend.rising_hooks[0] if trend.rising_hooks else
                     f"The one thing about {niche} nobody tells you")

        # Retention-learned guidance from the channel profile.
        target_ms = (profile.target_durations_ms[1] if profile.target_durations_ms else 45000)
        hook_ms = profile.avg_hook_len_ms or 2500
        hook_words = max(4, int(hook_ms / 350))  # ~350ms/word spoken

        script = None
        if llm.meta.name != "dryrun":
            script = _llm_script(llm, niche, language, hook_seed, trend, tone, hook_words, target_ms)
        if script is None:
            script = _heuristic_script(niche, language, hook_seed, trend, tone, hook_words, target_ms)
        return script


def _llm_script(llm, niche, language, hook_seed, trend, tone, hook_words, target_ms) -> Script | None:
    lang_instruction = (
        "Write in HINGLISH (Hindi in Roman script — natural for Indian social media). "
        "Example: 'Paison ke baare mein yeh baat koi nahi batata.'"
    ) if language == "hi" else f"Write in {language}."

    try:
        d = llm.complete_json(
            f"You write viral {tone} short-form scripts. {lang_instruction} "
            f"Keep it punchy, curiosity-driven. "
            f"CHANNEL DATA: best-performing hooks are under {hook_words} words; "
            f"best total duration is {target_ms//1000}s. "
            f"Return ONLY JSON.",
            f"Niche: {niche}\nSeed hook idea: {hook_seed}\n"
            f"Trending formats: {', '.join(trend.trending_formats[:3])}\n"
            f"Tone: {tone}\n"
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
    tags = [str(t).lstrip("#").lower() for t in d.get("hashtags", [])][:8] or ["reels", "viral"]
    full = hook + " " + " ".join(beats) + " " + cta
    return Script(title=hook[:60], language=language, niche=niche, hook=hook, body_sections=beats,
                  cta=cta, full_text=full, target_duration_ms=target_ms, shot_prompts=shots, hashtags=tags)


def _heuristic_script(niche, language, hook_seed, trend, tone, hook_words, target_ms) -> Script:
    if language == "hi":
        # Hinglish (Hindi written in Roman script — natural for Indian social media)
        beats = [
            f"{niche} ke baare mein yeh baat koi nahi batata.",
            "Asli baat bahut simple hai — ek chhota sa example deti hoon.",
            "Roz karo yeh ek cheez aur 30 din mein result khud dekho.",
        ]
        cta = "Aise aur tips ke liye follow karo."
        hook = hook_seed[:hook_words * 8] if len(hook_seed) > hook_words * 8 else hook_seed
    elif tone == "funny":
        beats = [
            f"Nobody told me this about {niche}, and it's hilarious.",
            "Here's what actually happens — and it's not what you think.",
            "Save this before it gets taken down.",
        ]
    elif tone == "motivational":
        beats = [
            f"This one principle changed how I approach {niche}.",
            "It's simple, but almost nobody does it consistently.",
            "Start today, and in 30 days you'll see the difference.",
        ]
    elif tone == "educational":
        beats = [
            f"Here's what most people get wrong about {niche}.",
            "The truth is simpler than you'd expect — and here's the proof.",
            "Apply this and you'll avoid the #1 mistake everyone makes.",
        ]
    else:
        beats = [
            f"Here's the part most people miss about {niche}.",
            "It comes down to one simple principle — and a quick example.",
            "Do this consistently and the results compound faster than you'd expect.",
        ]
    if language != "hi":
        cta = "Follow for one tip like this every day."
    shots = _visual_shots(niche, tone, beats)
    # Trim hook to learned word limit
    hook = hook_seed[:hook_words * 8] if len(hook_seed) > hook_words * 8 else hook_seed
    tags = ["reels", "viral", niche.split()[0].lower() if niche else "shorts"]
    full = f"{hook} " + " ".join(beats) + " " + cta
    return Script(title=hook[:60], language=language, niche=niche, hook=hook,
                  body_sections=beats, cta=cta, full_text=full, target_duration_ms=target_ms,
                  shot_prompts=shots, hashtags=tags)


def _visual_shots(niche: str, tone: str, beats: list[str]) -> list[str]:
    """Generate specific, visual B-roll prompts for each beat — not generic 'concept visual'."""
    n = niche.lower()
    if "finance" in n or "money" in n:
        return ["close-up of Indian rupee notes fanned on a wooden table, warm lighting",
                "screen recording of a savings app showing growing balance, green numbers",
                "person writing a budget plan in a notebook, pen circling a number"]
    elif "tech" in n or "ai" in n:
        return ["macro shot of a smartphone screen with AI chat interface, fingers typing",
                "circuit board close-up with glowing blue traces, cyberpunk aesthetic",
                "split screen: old bulky phone vs sleek modern phone side by side"]
    elif "fitness" in n or "health" in n:
        return ["dumbbells on a gym floor, dramatic side lighting, sweat droplets",
                "person doing push-ups, low angle, morning sun through window",
                "healthy meal prep: colorful vegetables in containers, top-down shot"]
    elif "food" in n or "cook" in n:
        return ["steam rising from a hot pan of Indian curry, close-up, golden hour",
                "hands chopping fresh vegetables on a wooden cutting board, fast motion",
                "finished dish plated beautifully, garnish being sprinkled, restaurant style"]
    else:
        # Generic but specific visual prompts per beat
        visuals = []
        for beat in beats:
            # Extract key words from the beat and make them visual
            key = beat.split(",")[0].split(".")[0][:40]
            visuals.append(f"cinematic shot illustrating: {key}, dramatic lighting, vertical composition")
        return visuals[:3] or ["cinematic establishing shot, dramatic sky, vertical composition"]
    tags = ["reels", "viral", niche.split()[0].lower() if niche else "shorts"]
    # Trim hook to learned word limit
    hook = hook_seed[:hook_words * 8] if len(hook_seed) > hook_words * 8 else hook_seed
    full = f"{hook} " + " ".join(beats) + " " + cta
    return Script(title=hook[:60], language=language, niche=niche, hook=hook,
                  body_sections=beats, cta=cta, full_text=full, target_duration_ms=target_ms,
                  shot_prompts=shots, hashtags=tags)
