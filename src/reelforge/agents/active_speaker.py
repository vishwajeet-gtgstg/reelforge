"""Active-speaker agent: face<->voice sync -> who-is-talking + 9:16 reframe hints.

Reframe hints keep the active speaker inside the central 9:16 safe zone when
cropping a landscape source (see edge cases in docs/components/agents/active_speaker.md).
"""

from __future__ import annotations

from reelforge.agents.base import Agent, StepContext
from reelforge.providers.base import Capability


class ActiveSpeakerAgent(Agent):
    """Detect who is talking (face+voice) and produce reframe hints."""

    name = "active_speaker"
    skills = [{"id": "analyze-active-speaker", "name": "Analyze Active Speaker", "description": "Face/voice sync + 9:16 reframe hints."}]

    def run(self, ctx: StepContext, video_ref, transcript):
        asd = ctx.registry.get(Capability.ACTIVE_SPEAKER)
        return asd.run(video_ref, transcript.diarization)
