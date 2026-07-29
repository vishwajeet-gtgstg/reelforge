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
        """Submit + poll + return result. Tries fal_client first; falls back to raw HTTP
        for multi-segment endpoints (e.g., kling-video/master/image-to-video) that
        fal_client can't resolve."""
        log.info("fal.subscribe", endpoint=model.endpoint, inputs=list(inputs.keys()))
        try:
            import fal_client
            result = fal_client.subscribe(model.endpoint, arguments=inputs)
            # Some models (e.g. flux/1.1.pro) return a completed status dict without
            # the output payload; recover it from response_url/response.
            if (isinstance(result, dict)
                    and not any(k in result for k in ("image", "video", "audio", "url", "images"))
                    and result.get("response_url")):
                rr = httpx.get(result["response_url"].rstrip("/") + "/response",
                               headers={"Authorization": f"Key {self.key}"}, timeout=60)
                if rr.status_code < 400:
                    result = rr.json()
            return result
        except Exception as e:  # noqa: BLE001
            err = str(e).lower()
            if "not found" in err or "path" in err:
                log.info("fal.fallback_raw", endpoint=model.endpoint, reason=str(e)[:80])
                return self._subscribe_raw(model.endpoint, inputs, max_wait)
            raise NonRetriableError(f"fal {model.endpoint} failed: {e}") from e

    def _subscribe_raw(self, endpoint: str, inputs: dict[str, Any],
                       max_wait: float = 300) -> dict[str, Any]:
        """Raw HTTP queue lifecycle (for endpoints fal_client can't handle).
        Uses the response_url from the submit response for polling (correct for
        multi-segment endpoints like kling-video/master/image-to-video)."""
        import time
        base = f"https://queue.fal.run/{endpoint}"
        headers = {"Authorization": f"Key {self.key}", "Content-Type": "application/json"}
        # Submit
        r = httpx.post(base, json={"input": inputs}, headers=headers, timeout=30)
        if r.status_code >= 400:
            raise NonRetriableError(f"fal raw submit {r.status_code}: {r.text[:300]}")
        rdata = r.json()
        request_id = rdata.get("request_id")
        # Use the response_url from the submit response for polling (correct queue path).
        response_url = rdata.get("response_url") or f"{base}/requests/{request_id}"
        log.info("fal.raw_submitted", endpoint=endpoint, request_id=request_id)
        # Poll status
        deadline = time.time() + max_wait
        while time.time() < deadline:
            sr = httpx.get(f"{response_url}/status", headers=headers, timeout=30)
            if sr.status_code >= 400:
                raise NonRetriableError(f"fal raw status {sr.status_code}: {sr.text[:200]}")
            try:
                sd = sr.json()
            except Exception:  # noqa: BLE001
                time.sleep(5)
                continue
            status = sd.get("status", "")
            if status == "COMPLETED":
                # THE FIX: fal's result is at /response (not the base request URL).
                # The submit response_url doesn't include /response — we must append it.
                result_url = response_url.rstrip("/") + "/response"
                try:
                    rr = httpx.get(result_url, headers=headers, timeout=60)
                    if rr.status_code < 400:
                        log.info("fal.raw_done", endpoint=endpoint, request_id=request_id)
                        return rr.json()
                except Exception:  # noqa: BLE001
                    pass
                # Fallback: try without /response (some endpoints differ)
                for url in [response_url, response_url.replace("queue.fal.run", "fal.run")]:
                    try:
                        rr = httpx.get(url, headers=headers, timeout=60)
                        if rr.status_code < 400:
                            return rr.json()
                    except Exception:  # noqa: BLE001
                        continue
                log.warning("fal.raw_result_fallback", endpoint=endpoint)
                return sd
            if status in ("FAILED", "ERROR"):
                raise NonRetriableError(f"fal {endpoint} failed: {sd}")
            time.sleep(5)
        raise NonRetriableError(f"fal {endpoint} timed out after {max_wait}s")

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
