"""Animated character avatar: Flux generates character → LTX animates it (G2-character).

For reels where a CHARACTER (Hulk/Doraemon/talking samosa/plant) tells a STORY with
MOVEMENT — not just a realistic talking-head lip-sync. The pipeline:
  1. Flux schnell generates the character image from a character_prompt
  2. fal LTX-Video animates it (image-to-video with a motion/scene prompt)
  3. VO narrates the story over the animated scene (no lip-sync; narration over animation)

$0.003/image (Flux) + $0.045/sec (LTX) = ~$0.05-0.15 per clip. Gated behind allow_paid + FAL_KEY.
"""

from __future__ import annotations

import os

from reelforge.core.errors import NonRetriableError
from reelforge.core.logging import get_logger
from reelforge.core.types import AssetRef
from reelforge.providers.base import AvatarProvider, Capability, License, ProviderMeta, Tier
from reelforge.providers.hosted import HostedModelConfig
from reelforge.providers.hosted.fal import FalAdapter
from reelforge.providers.registry import provider

log = get_logger("reelforge.providers.avatar_character")

_FLUX = "fal-ai/flux/schnell"                        # schnell = $0.003/img (dev was $0.025; 8x cheaper)
_VIDEO = "fal-ai/wan/v2.2-5b/image-to-video"        # Wan 2.2 5B = best motion quality per $


@provider(ProviderMeta(
    name="character_ltx", capability=Capability.AVATAR, license=License.MIT, tier=Tier.PAID,
    cost_usd_per_call_max=0.50, timeout_seconds=300, max_concurrency=1, requires_opt_in=True,
))
class CharacterLtxAvatar:
    """Flux character image → LTX image-to-video animation."""

    def __init__(self, tenant_id: str = "self") -> None:
        self.tenant_id = tenant_id
        self._adapter = None

    def _ensure(self):
        if self._adapter is None:
            key = os.environ.get("FAL_KEY", "")
            if not key:
                raise NonRetriableError("FAL_KEY not set")
            self._adapter = FalAdapter(key)

    def generate(self, face_image_uri: str, audio_uri: str, *,
                 duration_s: float | None = None, aspect: str = "9:16") -> AssetRef:
        """face_image_uri = character_prompt (not a face URL for this provider);
        audio_uri = scene_prompt (motion description). Flux→LTX→video."""
        self._ensure()

        character_prompt = face_image_uri  # overloaded: prompt instead of image URL
        scene_prompt = audio_uri or "character looking around, gentle movement, speaking gesture"

        # Step 1: Flux schnell generates character image (fast + cheap: 4 steps, $0.003)
        log.info("character.flux_start", prompt=character_prompt[:80])
        flux_model = HostedModelConfig(provider="fal", endpoint=_FLUX)
        flux_result = self._adapter.subscribe(flux_model, {
            "prompt": character_prompt + ", high quality, detailed, professional photography",
            "image_size": {"width": 720, "height": 1280},  # exact 9:16 so Wan accepts it
            "num_inference_steps": 4,
        })
        char_url = self._adapter.extract_url(flux_result, kind="image")
        char_ref = self._adapter.download(char_url, tenant_id=self.tenant_id,
                                          kind="image", mime="image/png",
                                          original_name="character.png")
        log.info("character.flux_done", asset_id=char_ref.asset_id[:12])

        # Step 2: Wan 14B animates the character image (image-to-video) — smooth, high-quality
        from reelforge.data.store import get_asset_store
        char_path = get_asset_store().get_local(char_ref.asset_id, self.tenant_id)
        char_cdn_url = self._adapter.upload(str(char_path))

        motion = f"{scene_prompt}, smooth cinematic camera movement, photorealistic, high quality"
        log.info("character.video_start", model=_VIDEO, motion=motion[:80])
        video_model = HostedModelConfig(provider="fal", endpoint=_VIDEO)
        video_result = self._adapter.subscribe(video_model, {
            "prompt": motion,
            "image_url": char_cdn_url,
            "enable_prompt_expansion": True,
            "negative_prompt": "static, frozen, no movement, blurry, distorted, morphed limbs, low quality, sliding",
            "num_frames": 121,           # ~5s at 24fps — good balance of motion + cost
            "resolution": "720p",
            "aspect_ratio": "9:16",
            "num_inference_steps": 25,   # fewer steps = faster + cheaper, still good
            "guidance_scale": 4.5,
            "interpolator_model": "film",
            "num_interpolated_frames": 1,
        }, max_wait=300)
        # Upload the character image to fal CDN (LTX needs a public URL)
        from reelforge.data.store import get_asset_store
        char_path = get_asset_store().get_local(char_ref.asset_id, self.tenant_id)
        char_cdn_url = self._adapter.upload(str(char_path))

        motion = f"{scene_prompt}, smooth cinematic camera, vertical 9:16"
        log.info("character.ltx_start", motion=motion[:80])
        video_model = HostedModelConfig(provider="fal", endpoint=_VIDEO)
        video_result = self._adapter.subscribe(video_model, {
            "prompt": motion,
            "image_url": char_cdn_url,
        })
        video_url = self._adapter.extract_url(video_result, kind="video")
        video_ref = self._adapter.download(video_url, tenant_id=self.tenant_id,
                                           kind="video", mime="video/mp4",
                                           original_name="character_animated.mp4")
        log.info("character.video_done", asset_id=video_ref.asset_id[:12], model=_VIDEO)
        return video_ref
