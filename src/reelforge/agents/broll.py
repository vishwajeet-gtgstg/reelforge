"""B-roll agent: shot prompts → visual cutaway images (pattern interrupts).

Uses ImageGenProvider (Flux schnell, ~$0.003/image) to generate a static image per
shot_prompt. These are overlaid as brief full-frame cutaways at beat boundaries in the
composition step — the "pattern interrupt" that resets viewer attention every few seconds
(the #2 retention driver after the hook). Much cheaper than video-gen ($0.01 vs $0.40+).
"""

from __future__ import annotations

from reelforge.agents.base import Agent, StepContext

_MAX_IMAGES = 4


class BrollAgent(Agent):
    """Generate B-roll cutaway images for each shot prompt."""

    name = "broll"
    skills = [{"id": "generate-broll", "name": "Generate B-roll",
               "description": "Cutaway images per shot prompt (pattern interrupts)."}]

    def run(self, ctx: StepContext, shot_prompts: list[str], target_duration_ms: int = 45_000) -> list:
        from reelforge.providers.base import Capability

        img = ctx.registry.get(Capability.IMAGE_GEN)
        prompts = (shot_prompts or [])[:_MAX_IMAGES] or ["cinematic establishing shot"]
        return [img.generate(p) for p in prompts]
