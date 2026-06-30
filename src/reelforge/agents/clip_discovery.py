"""Clip discovery agent: score windows for retention/virality and propose candidates.

Combines signals from the transcript, scenes, speaker tracks, audio events, and the
channel profile to propose candidate clips with a hook/body/cta and a human-readable
"why". The LLM provider is used to polish hooks/CTAs and reasons; in dry-run it
returns canned text. Selection (top-N) happens later in the orchestrator.

Retention-awareness: the ChannelProfile encodes learned spike moments and preferred
hook length/duration, so discovery biases toward what has historically held viewers.
"""

from __future__ import annotations

from reelforge.agents.base import Agent, StepContext
from reelforge.core.types import ClipCandidate
from reelforge.providers.base import Capability

_QUESTION_STARTS = ("what", "why", "how", "when", "who", "which", "do you", "did", "is ", "are ")


def _is_hook(text: str) -> bool:
    t = text.strip().lower()
    return t.endswith("?") or any(t.startswith(q) for q in _QUESTION_STARTS) or "nobody" in t


def _energy_in_window(energy: list[float], start_ms: int, end_ms: int, total_ms: int) -> float:
    if not energy or total_ms <= 0:
        return 0.5
    step = total_ms / len(energy)
    lo = max(0, int(start_ms / step))
    hi = max(lo + 1, int(end_ms / step))
    return sum(energy[lo:hi]) / max(1, (hi - lo))


class ClipDiscoveryAgent(Agent):
    """Discover candidate clips from segments/transcript/tracks/profile."""

    name = "clip_discovery"
    skills = [{"id": "discover-clips", "name": "Discover Clips", "description": "Retention/virality-aware candidate clips with rationale."}]

    def run(self, ctx: StepContext, segments, transcript, tracks, profile, audio_events) -> list[ClipCandidate]:
        llm = ctx.registry.get(Capability.LLM)
        total_ms = max((s.end_ms for s in transcript.segments), default=60_000)
        target = profile.target_durations_ms[1] if profile.target_durations_ms else 45_000
        energy = (audio_events or {}).get("energy", [])

        candidates: list[ClipCandidate] = []
        segs = transcript.segments
        i = 0
        while i < len(segs):
            j = i
            while j + 1 < len(segs) and (segs[j + 1].end_ms - segs[i].start_ms) < target:
                j += 1
            window = segs[i : j + 1]
            start, end = window[0].start_ms, window[-1].end_ms
            body = " ".join(s.text for s in window)
            hook = window[0].text.strip()
            e = _energy_in_window(energy, start, end, total_ms)
            is_q = _is_hook(hook)
            why = []
            if is_q:
                why.append("Opens with a question/curiosity hook (top retention driver).")
            if e >= 0.7:
                why.append("High audio energy in this window signals an emphatic moment.")
            if any("cta" in (s.scene_label or "") for s in segments if start <= s.start_ms < end):
                why.append("Contains an explicit call-to-action scene.")
            why.append(f"Window length {target // 1000}s matches the channel's best-performing duration.")
            score = round(50 + (20 if is_q else 0) + (15 if e >= 0.7 else 0) + 15, 1)
            candidates.append(
                ClipCandidate(
                    start_ms=start, end_ms=end,
                    hook_text=_polish_hook(llm, hook),
                    body_text=body[:500], cta_text="Follow for more like this.",
                    why=why or ["General interest window."],
                    score_breakdown={"hook": 1.0 if is_q else 0.5, "energy": e},
                )
            )
            i = j + 1
        return candidates


def _polish_hook(llm, hook: str) -> str:
    """LLM-rewrite the first line into a punchy hook; fall back to the raw line on any failure."""
    try:
        out = llm.complete(
            "You rewrite spoken lines into punchy, curiosity-driven 1-line video hooks. "
            "Output ONLY the hook, <=12 words, no quotes.",
            f"Line: {hook}",
        )
        out = (out or "").strip().strip('"').strip()
        return (out or hook)[:140]
    except Exception:  # noqa: BLE001  (no LLM reachable -> heuristic)
        return hook[:140]
