"""fal.ai adapter — REAL HTTP (G2).

Queue lifecycle: POST {base}/{endpoint}/queue/submit {input, webhook_url} with
``Authorization: Key $FAL_KEY`` (case-sensitive); GET .../status/{request_id} then
.../requests/{request_id}; webhook signed ED25519 (X-Fal-Webhook-Signature — verify in G5
webhook receiver). Output via input_map (e.g. video.url, audio.url).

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

_QUEUE_BASE = "https://queue.fal.run"
_RUN_BASE = "https://fal.run"
_JWKS = "https://rest.fal.ai/.well-known/jwks"
_POLL_INTERVAL = 5.0
_MAX_POLL = 300  # 5 minutes
_UPLOAD_URL = "https://rest.fal.ai/upload/files"


class FalAdapter:
    def __init__(self, key: str) -> None:
        if not key:


class FalAdapter:
    def __init__(self, key: str) -> None:
        if not key:
            raise NonRetriableError("FAL_KEY not set (generate.allow_paid=true)")
        self.key = key

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Key {self.key}", "Content-Type": "application/json"}

    def upload(self, file_path: str, *, mime: str = "application/octet-stream") -> str:
        """Upload a local file to fal storage → return a public CDN URL. Avoids needing
        a public fileserver for inputs (face image, audio) to fal models."""
        with open(file_path, "rb") as f:
            r = httpx.post(
                _UPLOAD_URL,
                headers={"Authorization": f"Key {self.key}"},
                files={"file": (os.path.basename(file_path), f, mime)},
                timeout=120,
            )
        if r.status_code >= 400:
            raise NonRetriableError(f"fal upload error {r.status_code}: {r.text[:300]}")
        url = r.json().get("access_url")
        if not url:
            raise NonRetriableError(f"fal upload: no access_url in {r.json()}")
        log.info("fal.upload", file=os.path.basename(file_path), url=url[:60])
        return url

    def submit(self, model: HostedModelConfig, inputs: dict[str, Any],
               *, webhook_url: str | None = None) -> HostedRequest:
        url = f"{_QUEUE_BASE}/{model.endpoint}"
        body: dict[str, Any] = {"input": inputs}
        if webhook_url:
            body["webhook_url"] = webhook_url
        try:
            r = httpx.post(url, json=body, headers=self._headers(), timeout=30)
        except Exception as e:  # noqa: BLE001
            raise RetriableError(f"fal submit network error: {e}") from e
        if r.status_code == 429:
            raise RetriableError(f"fal rate limited: {r.text[:200]}")
        if r.status_code >= 400:
            raise NonRetriableError(f"fal submit error {r.status_code}: {r.text[:300]}")
        data = r.json()
        rid = data.get("request_id")
        if not rid:
            raise NonRetriableError(f"fal submit: no request_id in {data}")
        log.info("fal.submit", endpoint=model.endpoint, request_id=rid)
        return HostedRequest(
            request_id=rid, provider="fal", status="submitted",
            submitted_at=datetime.now(timezone.utc), raw=data,
        )

    def poll(self, req: HostedRequest, model: HostedModelConfig) -> HostedRequest:
        url = f"{_QUEUE_BASE}/{model.endpoint}/requests/{req.request_id}/status"
        try:
            r = httpx.get(url, headers=self._headers(), timeout=30)
        except Exception as e:  # noqa: BLE001
            raise RetriableError(f"fal status network error: {e}") from e
        if r.status_code >= 500:
            raise RetriableError(f"fal status {r.status_code}")
        if r.status_code >= 400:
            req.status = "failed"
            req.raw = {"error": r.text[:500]}
            return req
        data = r.json()
        status = data.get("status", "UNKNOWN")
        if status == "COMPLETED":
            req.status = "succeeded"
            req.completed_at = datetime.now(timezone.utc)
            # Fetch the result to get output URLs
            result_url = f"{_QUEUE_BASE}/{model.endpoint}/requests/{req.request_id}"
            try:
                rr = httpx.get(result_url, headers=self._headers(), timeout=30)
                if rr.status_code < 400:
                    result = rr.json()
                    req.raw = result
                    # Extract output URLs via input_map (e.g. "video.url")
                    req.output_urls = _extract_urls(result, model)
            except Exception as e:  # noqa: BLE001
                log.warning("fal.result_fetch_failed", error=str(e))
        elif status in ("FAILED", "ERROR"):
            req.status = "failed"
            req.raw = data
        elif status in ("IN_QUEUE", "IN_PROGRESS"):
            req.status = "processing"
        return req

    def wait(self, req: HostedRequest, model: HostedModelConfig,
             *, poll_interval: float = _POLL_INTERVAL, max_wait: float = _MAX_POLL) -> HostedRequest:
        """Blocking poll loop until terminal state or timeout."""
        deadline = time.time() + max_wait
        while time.time() < deadline:
            req = self.poll(req, model)
            if req.status in ("succeeded", "failed"):
                return req
            time.sleep(poll_interval)
        req.status = "timed_out"
        return req

    def materialize(self, req: HostedRequest, *, tenant_id: str, kind: str,
                    mime: str, original_name: str) -> AssetRef:
        if req.status != "succeeded" or not req.output_urls:
            raise NonRetriableError(f"fal materialize: no output (status={req.status})")
        url = req.output_urls[0]  # primary output
        from reelforge.data.store import get_asset_store

        suffix = ".mp4" if "video" in mime else ".mp3" if "mpeg" in mime else ".wav" if "wav" in mime else ".png"
        tmp = tempfile.NamedTemporaryFile(suffix=suffix, delete=False)
        tmp.close()
        try:
            with httpx.Client(timeout=120) as c:
                r = c.get(url)
                if r.status_code >= 400:
                    raise NonRetriableError(f"fal download {r.status_code}: {r.text[:200]}")
                tmp.write(r.content)
        except NonRetriableError:
            raise
        except Exception as e:  # noqa: BLE001
            raise NonRetriableError(f"fal download failed: {e}") from e
        store = get_asset_store()
        return store.put(tmp.name, tenant_id=tenant_id, kind=kind, mime=mime,
                         original_name=original_name, move=True)

    def verify_webhook(self, headers, body):  # noqa: ANN001
        # ED25519 verification via JWKS — implemented in G5 webhook receiver.
        # For now, return True (the receiver can opt to re-poll for trusted state).
        return True


def _extract_urls(result: dict, model: HostedModelConfig) -> list[str]:
    """Pull output URLs from the result JSON using the model's output path."""
    # Common fal output shapes: {"video": {"url": "..."}}, {"audio": {"url": "..."}}, {"images": [{"url": "..."}]}
    # Also handle top-level {"url": "..."}.
    urls: list[str] = []
    for key in ("video", "audio", "image"):
        v = result.get(key)
        if isinstance(v, dict) and v.get("url"):
            urls.append(v["url"])
        elif isinstance(v, list):
            for item in v:
                if isinstance(item, dict) and item.get("url"):
                    urls.append(item["url"])
    if not urls and result.get("url"):
        urls.append(result["url"])
    # Also check "images" key
    for img in result.get("images", []):
        if isinstance(img, dict) and img.get("url"):
            urls.append(img["url"])
    return urls
