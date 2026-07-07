"""SadTalker avatar provider — BUDGET talking-head (~$0.07/run, 20x cheaper than OmniHuman).

face image + audio → lip-synced video via fal-ai/sadtalker. Lower quality than OmniHuman
(256x256 vs 832x1472) but FLAT cost per run regardless of duration — ideal for iterating.
Switch to OmniHuman (``providers.avatar="fal_omnihuman"``) for final polished content.

Inputs: source_image_url + driven_audio_url (fal SadTalker's field names).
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

log = get_logger("reelforge.providers.avatar_sadtalker")

_ENDPOINT = "fal-ai/sadtalker"


@provider(ProviderMeta(
    name="fal_sadtalker", capability=Capability.AVATAR, license=License.MIT, tier=Tier.PAID,
    cost_usd_per_call_max=0.10, timeout_seconds=300, max_concurrency=1, requires_opt_in=True,
))
class FalSadTalkerAvatar:
    """fal SadTalker: budget talking-head (~$0.07/run, flat cost)."""

    def __init__(self, tenant_id: str = "self") -> None:
        self.tenant_id = tenant_id
        self._adapter: FalAdapter | None = None
        self._model = HostedModelConfig(
            provider="fal", endpoint=_ENDPOINT,
            price_per_call=0.07, aspect="9:16",
        )

    def generate(self, face_image_uri: str, audio_uri: str, *,
                 duration_s: float | None = None, aspect: str = "9:16") -> AssetRef:
        if self._adapter is None:
            self._adapter = FalAdapter(os.environ.get("FAL_KEY", ""))
        from reelforge.data.store import get_asset_store

        store = get_asset_store()
        face_url = _resolve_url(face_image_uri, store, self.tenant_id, self._adapter)
        audio_url = _resolve_url(audio_uri, store, self.tenant_id, self._adapter)

        log.info("avatar.sadtalker.submit", face=face_url[:50])
        result = self._adapter.subscribe(self._model, {
            "source_image_url": face_url,
            "driven_audio_url": audio_url,
        })
        avatar_url = self._adapter.extract_url(result, kind="video")
        ref = self._adapter.download(avatar_url, tenant_id=self.tenant_id,
                                     kind="video", mime="video/mp4",
                                     original_name="avatar_sadtalker.mp4")
        log.info("avatar.sadtalker.done", asset_id=ref.asset_id[:12], cost_usd=0.07)
        return ref


def _resolve_url(uri: str, store, tenant_id: str, adapter: FalAdapter) -> str:
    if uri.startswith("https://"):
        return uri
    if uri.startswith("asset://"):
        path = store.get_local(uri[len("asset://"):], tenant_id)
    else:
        path = uri
    return adapter.upload(str(path))
