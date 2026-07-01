"""Replicate adapter (skeleton — real HTTP lands in G1+).

Shape: POST /v1/predictions {version, input, webhook, webhook_events_filter:["completed"]},
Authorization: Bearer $REPLICATE_API_TOKEN; poll GET /v1/predictions/{id}; output on
``replicate.delivery``/``replicate.com`` (allowlist). Free-tier webhooks are unsigned ->
treat as a wake-up then poll for trusted state.

Gated behind ``generate.allow_paid`` + ``REPLICATE_API_TOKEN``; never reached in DryRun.
"""

from __future__ import annotations

from reelforge.core.errors import NonRetriableError
from reelforge.providers.hosted import HostedAdapter, HostedModelConfig, HostedRequest

_ALLOW_DOMAINS = ("replicate.delivery", "replicate.com")
_BASE = "https://api.replicate.com/v1"


class ReplicateAdapter:
    def __init__(self, token: str) -> None:
        if not token:
            raise NonRetriableError("REPLICATE_API_TOKEN not set (generate.allow_paid=true)")
        self.token = token

    def submit(self, model, inputs, *, webhook_url=None):  # noqa: ANN001
        raise NonRetriableError("ReplicateAdapter.submit lands in G1 (dry-run uses DryRun providers)")

    def poll(self, req, model):  # noqa: ANN001
        raise NonRetriableError("ReplicateAdapter.poll lands in G1")

    def materialize(self, req, *, tenant_id, kind, mime, original_name):  # noqa: ANN001
        raise NonRetriableError("ReplicateAdapter.materialize lands in G1")

    def verify_webhook(self, headers, body):  # noqa: ANN001
        # Replicate free-tier webhooks are unsigned -> always re-poll for trusted state.
        return True
