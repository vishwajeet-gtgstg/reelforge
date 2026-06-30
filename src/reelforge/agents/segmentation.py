"""Segmentation agent: split source into coherent scenes/shots + topic boundaries."""

from __future__ import annotations

from reelforge.agents.base import Agent, StepContext
from reelforge.providers.base import Capability


class SegmentationAgent(Agent):
    """Segment the video into scenes/shots with topic labels."""

    name = "segmentation"
    skills = [{"id": "segment-scenes", "name": "Segment Scenes", "description": "Scene/shot detection with topic boundaries."}]

    def run(self, ctx: StepContext, video_ref, transcript):
        vision = ctx.registry.get(Capability.VISION)
        return vision.segment(video_ref)
