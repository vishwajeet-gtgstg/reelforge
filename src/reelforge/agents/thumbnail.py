"""Thumbnail agent: generate/select a thumbnail (+ JPG variant for the Shorts bug)."""

from __future__ import annotations

from reelforge.agents.base import Agent, StepContext
from reelforge.providers.base import Capability


class ThumbnailAgent(Agent):
    """Make a thumbnail (and a JPG fallback for the YT Shorts thumbnails.set bug)."""

    name = "thumbnail"
    skills = [{"id": "make-thumbnail", "name": "Make Thumbnail", "description": "Generate/select a thumbnail with variants."}]

    def run(self, ctx: StepContext, reel_ref, scored):
        img = ctx.registry.get(Capability.IMAGE_GEN)
        prompt = f"Bold click-worthy thumbnail: {scored.candidate.hook_text[:80]}"
        thumb = img.generate(prompt)
        return thumb
