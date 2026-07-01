"""B-roll agent: shot prompts -> generated B-roll video clips (3-6s, 9:16).

Calls VideoGenProvider.generate(prompt, duration_s) per shot. G0 uses DryRunVideoGen
(placeholders). G3 wires Runway/fal/ltx. Capped to keep cost/latency bounded.
"""

from __future__ import annotations

from reelforge.agents.base import StepContext
from reelforge.agents.base import Agent

_MAX_CLIPS = 4


class BrollAgent(Agent):
    """Generate B-roll clips for each shot prompt."""

    name = "broll"
    skills = [{"id": "generate-broll", "name": "Generate B-roll",
               "description": "Short generated video clips per shot prompt."}]

    def run(self, ctx: StepContext, shot_prompts: list[str], target_duration_ms: int = 45_000) -> list:
        from reelforge.providers.base import Capability

        vgen = ctx.registry.get(Capability.VIDEO_GEN)
        prompts = (shot_prompts or [])[:_MAX_CLIPS] or ["cinematic b-roll establishing shot"]
        # even-split clip durations across the target
        per = max(3.0, min(6.0, (target_duration_ms / 1000.0) / max(len(prompts), 1)))
        return [vgen.generate(p, duration_s=per) for p in prompts]
