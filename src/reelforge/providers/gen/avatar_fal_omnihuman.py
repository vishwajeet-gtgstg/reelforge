"""fal OmniHuman avatar provider — talking-head (G2).

face image + audio -> lip-synced talking video via fal-ai/bytedance/omnihuman.
$0.14/sec output; ≤30s per call (AvatarAgent chunks longer VO). 9:16 portrait.

Gated behind generate.allow_paid + FAL_KEY.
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

log = get_logger("reelforge.providers.avatar")

_ENDPOINT = "fal-ai/bytedance/omnihuman"


@provider(ProviderMeta(
    name="fal_omnihuman", capability=Capability.AVATAR, license=License.MIT, tier=Tier.PAID,
    cost_usd_per_call_max=5.0, timeout_seconds=300, max_concurrency=1, requires_opt_in=True,
))
class FalOmniHumanAvatar:
    """fal OmniHuman: face image + audio -> lip-synced talking video."""

    def __init__(self, tenant_id: str = "self") -> None:
        self.tenant_id = tenant_id
        self._adapter = None
        self._model = None

    def _ensure(self):
        if self._adapter is None:
            key = os.environ.get("FAL_KEY", "")
            if not key:
                raise NonRetriableError("FAL_KEY not set")
            self._adapter = FalAdapter(key)
            self._model = HostedModelConfig(
                provider="fal", endpoint=_ENDPOINT,
                price_per_sec=0.14, max_duration_s=30.0, aspect="9:16",
            )

    def generate(self, face_image_uri: str, audio_uri: str, *,
                 duration_s: float | None = None, aspect: str = "9:16") -> AssetRef:
        self._ensure()
        from reelforge.data.store import get_asset_store

        store = get_asset_store()

        # Upload face + audio to fal storage (gets public CDN URLs, no fileserver needed).
        face_url = _resolve_url(face_image_uri, store, self.tenant_id, self._adapter, "image/png")
        audio_url = _resolve_url(audio_uri, store, self.tenant_id, self._adapter, "audio/mpeg")

        inputs = {"image_url": face_url, "audio_url": audio_url}
        log.info("avatar.omnihuman.submit", face=face_url[:60], audio=audio_url[:60],
                 duration_s=duration_s)

        req = self._adapter.submit(self._model, inputs)
        req = self._adapter.wait(req, self._model, poll_interval=5.0, max_wait=300)

        if req.status != "succeeded":
            raise NonRetriableError(f"OmniHuman avatar failed: status={req.status} raw={str(req.raw)[:300]}")

        ref = self._adapter.materialize(req, tenant_id=self.tenant_id,
                                        kind="video", mime="video/mp4",
                                        original_name="avatar_omnihuman.mp4")
        cost = (duration_s or 30.0) * self._model.price_per_sec
        log.info("avatar.omnihuman.done", asset_id=ref.asset_id[:12],
                 cost_usd=round(cost, 2))
        return ref


def _resolve_url(uri: str, store, tenant_id: str, adapter, mime: str) -> str:
    """Resolve a URI to a public HTTPS URL fal can fetch.

    - ``https://...`` → pass through
    - ``asset://<id>`` → local file → upload to fal storage → CDN URL
    - bare path → local file → upload to fal storage → CDN URL
    """
    if uri.startswith("https://"):
        return uri
    # Resolve to a local file path
    if uri.startswith("asset://"):
        path = store.get_local(uri[len("asset://"):], tenant_id)
    else:
        path = uri
    # Upload to fal → get CDN URL (avoids needing fileserver + cloudflared)
    return adapter.upload(str(path), mime=mime)
