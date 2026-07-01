"""fal.ai adapter (skeleton — real HTTP lands in G1+).

Shape: POST {base}/{endpoint}/queue/submit {input, webhook_url}, Authorization: ``Key $FAL_KEY``
(case-sensitive!); GET .../status/{request_id} then .../requests/{request_id}; webhook signed
ED25519 (``X-Fal-Webhook-Signature``, verify vs https://rest.fal.ai/.well-known/jwks).

Gated behind ``generate.allow_paid`` + ``FAL_KEY``; never reached in DryRun.
"""

from __future__ import annotations

from reelforge.core.errors import NonRetriableError

_BASE = "https://fal.run"
_JWKS = "https://rest.fal.ai/.well-known/jwks"


class FalAdapter:
    def __init__(self, key: str) -> None:
        if not key:
            raise NonRetriableError("FAL_KEY not set (generate.allow_paid=true)")
        self.key = key

    def submit(self, model, inputs, *, webhook_url=None):  # noqa: ANN001
        raise NonRetriableError("FalAdapter.submit lands in G1 (dry-run uses DryRun providers)")

    def poll(self, req, model):  # noqa: ANN001
        raise NonRetriableError("FalAdapter.poll lands in G1")

    def materialize(self, req, *, tenant_id, kind, mime, original_name):  # noqa: ANN001
        raise NonRetriableError("FalAdapter.materialize lands in G1")

    def verify_webhook(self, headers, body):  # noqa: ANN001
        # ED25519 verification vs JWKS — implemented in G5.
        raise NonRetriableError("FalAdapter.verify_webhook lands in G5")
