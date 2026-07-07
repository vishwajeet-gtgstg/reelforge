"""Avatar agent: face image + voiceover audio → lip-synced talking-head video.

G2: when the channel has no avatar face set, generates one via Flux (fal) automatically.
Calls AvatarProvider.generate(face_image_uri, audio_uri, duration_s). Chunking for VO >30s
lands with the orchestrator integration (G2.1).
"""

from __future__ import annotations

from reelforge.agents.base import Agent, StepContext
from reelforge.core.logging import get_logger

log = get_logger("reelforge.agents.avatar")


class AvatarAgent(Agent):
    """Generate the talking-head avatar video from a face image + voiceover."""

    name = "avatar"
    skills = [{"id": "generate-avatar", "name": "Generate Avatar",
               "description": "Talking-head video from a face image + audio."}]

    def run(self, ctx: StepContext, face_image_uri: str, voiceover_uri: str,
            *, duration_s: float | None = None, niche: str = "creator", gender: str = "male"):
        from reelforge.providers.base import Capability

        # If no face image provided, generate one via Flux (fal) — gender-matched.
        if not face_image_uri or face_image_uri == "asset://placeholder-face":
            face_image_uri = self._generate_face(ctx, niche, gender)

        avatar = ctx.registry.get(Capability.AVATAR)
        return avatar.generate(face_image_uri, voiceover_uri, duration_s=duration_s, aspect="9:16")

    def _generate_face(self, ctx: StepContext, niche: str, gender: str = "male") -> str:
        """Generate a gender-matched face image via Flux (fal) when the channel has none."""
        from reelforge.providers.hosted import HostedModelConfig
        from reelforge.providers.hosted.fal import FalAdapter

        log.info("avatar.face_generating", niche=niche, gender=gender, reason="no channel face set")
        import os
        key = os.environ.get("FAL_KEY", "")
        if not key:
            return "asset://placeholder-face"  # DryRun fallback
        adapter = FalAdapter(key)
        model = HostedModelConfig(provider="fal", endpoint="fal-ai/flux/schnell")
        result = adapter.subscribe(model, {
            "prompt": (
                f"professional headshot portrait of a confident {gender} Indian content creator, "
                f"{niche} expert, studio lighting, neutral background, looking directly at camera, "
                "natural expression, high detail face"
            ),
            "image_size": {"width": 576, "height": 1024},
            "num_inference_steps": 4,
        })
        face_url = adapter.extract_url(result, kind="image")
        ref = adapter.download(face_url, tenant_id=ctx.tenant_id, kind="image",
                               mime="image/png", original_name="avatar_face.png")
        log.info("avatar.face_generated", asset_id=ref.asset_id[:12], gender=gender)
        return ref.uri or f"asset://{ref.asset_id}"
