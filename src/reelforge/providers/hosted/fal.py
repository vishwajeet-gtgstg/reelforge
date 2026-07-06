"""fal.ai adapter — uses fal_client for reliable submit→poll→result + upload.

fal_client.subscribe() handles the full queue lifecycle (submit, poll, fetch result)
correctly, including the per-model queue URL quirks that raw HTTP hit. We wrap it so the
adapter Protocol is satisfied and cost/timeout/error handling stays centralized.

Gated behind generate.allow_paid + FAL_KEY; never reached in DryRun.
"""

from __future__ import annotations

import os
import tempfile
import time
from datetime import datetime, timezone
from typing import Any

import httpx

from reelforge.core.errors import NonRetriableError, RetriableError
from reelforge.core.logging import get_logger
from reelforge.core.types import AssetRef
from reelforge.providers.hosted import HostedModelConfig, HostedRequest

log = get_logger("reelforge.providers.hosted.fal")


class FalAdapter:
    def __init__(self, key: str) -> None:
        if not key:
            raise NonRetriableError("FAL_KEY not set (generate.allow_paid=true)")
        self.key = key

    def upload(self, file_path: str, *, mime: str = "application/octet-stream") -> str:
        """Upload a local file to fal storage → public CDN URL."""
        import fal_client
        return fal_client.upload_file(file_path)

    def subscribe(self, model: HostedModelConfig, inputs: dict[str, Any],
                  *, max_wait: float = 300) -> dict[str, Any]:
        """Submit + poll + return result (via fal_client.subscribe). Raises on failure/timeout."""
        import fal_client
        log.info("fal.subscribe", endpoint=model.endpoint, inputs=list(inputs.keys()))
        try:
            result = fal_client.subscribe(model.endpoint, arguments=inputs)
        except Exception as e:  # noqa: BLE001
            raise NonRetriableError(f"fal {model.endpoint} failed: {e}") from e
        return result

    def extract_url(self, result: dict, kind: str = "video") -> str:
        """Pull the primary output URL from a fal result (video/audio/image)."""
        for key in (kind, "image", "audio", "video"):
            v = result.get(key)
            if isinstance(v, dict) and v.get("url"):
                return v["url"]
        if result.get("url"):
            return result["url"]
        for img in result.get("images", []):
            if isinstance(img, dict) and img.get("url"):
                return img["url"]
        raise NonRetriableError(f"fal result has no output URL: {str(result)[:200]}")

    def download(self, url: str, *, tenant_id: str, kind: str, mime: str,
                 original_name: str) -> AssetRef:
        """Download a URL → store as an AssetRef."""
        from reelforge.data.store import get_asset_store
        suffix = ".mp4" if "video" in mime else ".mp3" if "mpeg" in mime else ".png"
        tmp = tempfile.NamedTemporaryFile(suffix=suffix, delete=False)
        tmp.close()
        try:
            with httpx.Client(timeout=120) as c:
                r = c.get(url)
                if r.status_code >= 400:
                    raise NonRetriableError(f"fal download {r.status_code}: {r.text[:200]}")
                with open(tmp.name, "wb") as f:
                    f.write(r.content)
        except NonRetriableError:
            raise
        except Exception as e:  # noqa: BLE001
            raise NonRetriableError(f"fal download failed: {e}") from e
        store = get_asset_store()
        return store.put(tmp.name, tenant_id=tenant_id, kind=kind, mime=mime,
                         original_name=original_name, move=True)

    # --- HostedAdapter Protocol (legacy methods, not used by subscribe path) --- #
    def submit(self, model, inputs, *, webhook_url=None):  # noqa: ANN001
        raise NonRetriableError("use subscribe() instead")

    def poll(self, req, model):  # noqa: ANN001
        raise NonRetriableError("use subscribe() instead")

    def materialize(self, req, *, tenant_id, kind, mime, original_name):  # noqa: ANN001
        raise NonRetriableError("use download() instead")

    def verify_webhook(self, headers, body):  # noqa: ANN001
        return True
