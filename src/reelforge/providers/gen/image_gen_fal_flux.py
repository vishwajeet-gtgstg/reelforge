"""fal Flux schnell image provider — B-roll cutaway images + thumbnails ($0.003/image).

Generates 9:16 images for B-roll cutaways at beat boundaries (pattern interrupts) and
thumbnails. Uses fal_client.subscribe (same reliable queue path as the avatar providers).
"""

from __future__ import annotations

import os

from reelforge.core.errors import NonRetriableError
from reelforge.core.logging import get_logger
from reelforge.core.types import AssetRef
from reelforge.providers.base import Capability, ImageGenProvider, License, ProviderMeta, Tier
from reelforge.providers.hosted import HostedModelConfig
from reelforge.providers.hosted.fal import FalAdapter
from reelforge.providers.registry import provider

log = get_logger("reelforge.providers.image_gen")

_ENDPOINT = "fal-ai/flux/schnell"


@provider(ProviderMeta(
    name="fal_flux", capability=Capability.IMAGE_GEN, license=License.MIT, tier=Tier.PAID,
    cost_usd_per_call_max=0.01, timeout_seconds=60, max_concurrency=2, requires_opt_in=True,
))
class FalFluxImageGen:
    """fal Flux schnell: prompt → 9:16 image (~$0.003/image)."""

    def __init__(self, tenant_id: str = "self") -> None:
        self.tenant_id = tenant_id
        self._adapter: FalAdapter | None = None
        self._model = HostedModelConfig(
            provider="fal", endpoint=_ENDPOINT,
            price_per_call=0.003, aspect="9:16",
        )

    def generate(self, prompt: str, *, ref_face_uri: str | None = None) -> AssetRef:
        if self._adapter is None:
            self._adapter = FalAdapter(os.environ.get("FAL_KEY", ""))
        log.info("flux.generate", prompt=prompt[:60])
        result = self._adapter.subscribe(self._model, {
            "prompt": f"{prompt}, vertical 9:16 composition, high quality, vibrant",
            "image_size": {"width": 576, "height": 1024},
            "num_inference_steps": 4,
        })
        img_url = self._adapter.extract_url(result, kind="image")
        ref = self._adapter.download(img_url, tenant_id=self.tenant_id,
                                     kind="image", mime="image/png",
                                     original_name="broll_flux.png")
        log.info("flux.done", asset_id=ref.asset_id[:12])
        return ref
