"""Seedance (ByteDance) text/image-to-video provider — VIDEO_GEN.

Pure-scene video generation for the Generate pipeline: a visual prompt (and an
optional key-frame image) -> a short 9:16 mp4 clip. SceneRenderer's ``scene_video``
mode uses this for original reels (Seedance scene + TTS narration, no avatar).

Gated behind ``generate.allow_paid=true`` + ``FAL_KEY``; never reached in DryRun
(the registry falls back to the DryRun video-gen impl). Endpoint + params are
env-overridable so the model can be swapped without code changes.

Cost: ~$0.15–0.50/clip (Seedance 1.0 pro); capped by ``generate.default_cost_ceiling_usd``.
"""

from __future__ import annotations

import os

from reelforge.core.errors import NonRetriableError
from reelforge.core.logging import get_logger
from reelforge.core.types import AssetRef
from reelforge.providers.base import (
    Capability,
    License,
    ProviderMeta,
    Tier,
)
from reelforge.providers.hosted import HostedModelConfig
from reelforge.providers.hosted.fal import FalAdapter
from reelforge.providers.registry import provider

log = get_logger("reelforge.providers.video_gen_seedance")

# Seedance 1.0 pro on fal. Override via env to swap to lite / a future "2.0" model.
_T2V = os.environ.get(
    "REELFORGE__PROVIDERS__SEEDANCE__T2V_ENDPOINT",
    "fal-ai/bytedance/seedance/v1/pro/text-to-video",
)
_I2V = os.environ.get(
    "REELFORGE__PROVIDERS__SEEDANCE__I2V_ENDPOINT",
    "fal-ai/bytedance/seedance/v1/pro/image-to-video",
)


@provider(
    ProviderMeta(
        name="seedance",
        capability=Capability.VIDEO_GEN,
        license=License.MIT,
        tier=Tier.PAID,
        cost_usd_per_call_max=0.50,
        timeout_seconds=300,
        max_concurrency=1,
        requires_opt_in=True,
    )
)
class SeedanceVideoGen:
    """Seedance text-to-video (or image-to-video) -> AssetRef mp4."""

    def __init__(self, tenant_id: str = "self") -> None:
        self.tenant_id = tenant_id
        key = os.environ.get("FAL_KEY", "")
        if not key:
            raise NonRetriableError("FAL_KEY not set (generate.allow_paid=true)")
        self._adapter = FalAdapter(key)

    def generate(
        self, prompt: str, *, duration_s: float = 5.0, image_url: str | None = None
    ) -> AssetRef:
        """Render a 9:16 clip. t2v by default; i2v when ``image_url`` is given.

        Seedance accepts discrete durations (5s or 10s); snap to the nearest.
        """
        endpoint = _I2V if image_url else _T2V
        duration = "10" if duration_s >= 7.5 else "5"
        inputs: dict = {
            "prompt": prompt,
            "aspect_ratio": "9:16",
            "resolution": "720p",
            "duration": duration,
        }
        if image_url:
            inputs["image_url"] = image_url

        log.info("seedance.start", endpoint=endpoint, duration=duration, prompt=prompt[:80])
        model = HostedModelConfig(provider="fal", endpoint=endpoint)
        result = self._adapter.subscribe(model, inputs, max_wait=300)
        video_url = self._adapter.extract_url(result, kind="video")
        ref = self._adapter.download(
            video_url,
            tenant_id=self.tenant_id,
            kind="video",
            mime="video/mp4",
            original_name="seedance_scene.mp4",
        )
        log.info("seedance.done", asset=ref.asset_id[:12], endpoint=endpoint)
        return ref


__all__ = ["SeedanceVideoGen"]
