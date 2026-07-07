"""Ken Burns avatar: Flux photorealistic image + ffmpeg zoom/pan (always sharp, no artifacts).

Instead of video-gen (which can produce blurry/choppy/breaking animation), this generates a
PHOTOREALISTIC image via Flux dev and applies a smooth camera zoom-in (Ken Burns effect) via
ffmpeg's ``zoompan`` filter. The result: professional, always-sharp "movement" with zero
video-gen artifacts. Cheaper too (~$0.025 image vs ~$0.05-0.50/sec video-gen).

Mode: avatar_mode="ken_burns" in GeneratePrefs. face_image_uri=character_prompt, audio_uri=unused.
"""

from __future__ import annotations

import os
import subprocess
import tempfile

from reelforge.core.errors import NonRetriableError
from reelforge.core.logging import get_logger
from reelforge.core.types import AssetRef
from reelforge.providers.base import AvatarProvider, Capability, License, ProviderMeta, Tier
from reelforge.providers.hosted import HostedModelConfig
from reelforge.providers.hosted.fal import FalAdapter
from reelforge.providers.registry import provider

log = get_logger("reelforge.providers.ken_burns")

_FLUX = "fal-ai/flux/dev"


@provider(ProviderMeta(
    name="ken_burns", capability=Capability.AVATAR, license=License.MIT, tier=Tier.PAID,
    cost_usd_per_call_max=0.05, timeout_seconds=120, max_concurrency=1, requires_opt_in=True,
))
class KenBurnsAvatar:
    """Flux dev image → ffmpeg zoompan (smooth camera zoom, always sharp)."""

    def __init__(self, tenant_id: str = "self") -> None:
        self.tenant_id = tenant_id

    def generate(self, face_image_uri: str, audio_uri: str, *,
                 duration_s: float | None = None, aspect: str = "9:16") -> AssetRef:
        from reelforge.data.store import get_asset_store

        character_prompt = face_image_uri  # overloaded: Flux prompt
        duration = max(3.0, min(15.0, duration_s or 10.0))
        key = os.environ.get("FAL_KEY", "")
        if not key:
            raise NonRetriableError("FAL_KEY not set")

        # Step 1: Flux dev generates a photorealistic character image
        log.info("kenburns.flux_start", prompt=character_prompt[:80])
        adapter = FalAdapter(key)
        flux_model = HostedModelConfig(provider="fal", endpoint=_FLUX)
        result = adapter.subscribe(flux_model, {
            "prompt": character_prompt + ", photorealistic, 8k, professional photography, highly detailed, "
                       "cinematic lighting, sharp focus",
            "image_size": {"width": 1024, "height": 1536},
            "num_inference_steps": 20,
            "guidance_scale": 3.5,
        })
        img_url = adapter.extract_url(result, kind="image")
        img_ref = adapter.download(img_url, tenant_id=self.tenant_id, kind="image",
                                   mime="image/png", original_name="character_kb.png")
        log.info("kenburns.flux_done", asset_id=img_ref.asset_id[:12])

        # Step 2: ffmpeg zoompan — slow zoom-in over the image
        store = get_asset_store()
        img_path = str(store.get_local(img_ref.asset_id, self.tenant_id))
        out = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False)
        out.close()
        total_frames = int(duration * 30)
        try:
            # Scale up 2x so the zoom has room to crop without quality loss.
            subprocess.run([
                "ffmpeg", "-y", "-loglevel", "error",
                "-loop", "1", "-i", img_path,
                "-t", f"{duration:.1f}", "-r", "30",
                "-vf", (
                    f"scale=2160:3840:force_original_aspect_ratio=increase,"
                    f"crop=2160:3840,"
                    f"zoompan=z='min(zoom+0.0006,1.3)':"
                    f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
                    f"d={total_frames}:s=1080x1920:fps=30"
                ),
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
                out.name,
            ], check=True, timeout=120)
        except Exception as e:  # noqa: BLE001
            raise NonRetriableError(f"Ken Burns ffmpeg failed: {e}") from e

        ref = store.put(out.name, tenant_id=self.tenant_id, kind="video", mime="video/mp4",
                        original_name="character_kenburns.mp4", move=True)
        log.info("kenburns.done", asset_id=ref.asset_id[:12], duration_s=duration)
        return ref
