"""Avatar agent: face image + voiceover audio -> lip-synced talking-head video.

Calls AvatarProvider.generate(face_image_uri, audio_uri, duration_s). G0 uses DryRunAvatar
(placeholder). G2 wires fal OmniHuman (chunking <=30s) + the channel face + consent gate.
"""

from __future__ import annotations

from reelforge.agents.base import Agent, StepContext


class AvatarAgent(Agent):
    """Generate the talking-head avatar video from a face image + voiceover."""

    name = "avatar"
    skills = [{"id": "generate-avatar", "name": "Generate Avatar",
               "description": "Talking-head video from a face image + audio."}]

    def run(self, ctx: StepContext, face_image_uri: str, voiceover_uri: str,
            *, duration_s: float | None = None):
        from reelforge.providers.base import Capability

        avatar = ctx.registry.get(Capability.AVATAR)
        return avatar.generate(face_image_uri, voiceover_uri, duration_s=duration_s, aspect="9:16")
