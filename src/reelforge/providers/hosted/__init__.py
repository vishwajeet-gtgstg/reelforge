"""Hosted-generation adapter abstraction (the plug-and-play seam for Replicate/fal/...).

All hosted generation (talking-head, video-gen, TTS, image) is async: submit -> request_id
-> poll/webhook -> output URL -> download -> AssetRef, with per-run pricing and webhook
signature verification. A generic adapter avoids re-implementing this per provider/model.

G0 ships the types + Protocol + skeleton adapters (DryRun short-circuits them — they're
never called when ``generate.allow_paid=false``). Real HTTP submit/poll/materialize lands in
G1 (Replicate/fal), G2 (avatar), G3 (video-gen).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Protocol

from reelforge.core.types import AssetRef


@dataclass
class HostedModelConfig:
    """One row of ``[generate.models.<name>]``: how to call a hosted model + its price."""

    provider: str            # replicate | fal | elevenlabs | runway | heygen
    endpoint: str            # model endpoint/path
    version: str = ""        # Replicate pinned version hash
    price_per_sec: float = 0.0
    price_per_call: float = 0.0
    price_per_1k_chars: float = 0.0
    max_duration_s: float = 0.0      # 0 = no hard cap
    aspect: str = "9:16"
    input_map: dict[str, str] = field(default_factory=dict)   # our-arg -> provider-input
    params: dict[str, Any] = field(default_factory=dict)


@dataclass
class HostedRequest:
    request_id: str
    provider: str
    status: str = "submitted"        # submitted | processing | succeeded | failed
    output_urls: list[str] = field(default_factory=list)
    cost_usd: float = 0.0
    submitted_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    completed_at: datetime | None = None
    raw: dict[str, Any] = field(default_factory=dict)


class HostedAdapter(Protocol):
    """Async hosted-inference lifecycle. Implementations: ReplicateAdapter, FalAdapter."""

    def submit(self, model: HostedModelConfig, inputs: dict[str, Any],
               *, webhook_url: str | None = None) -> HostedRequest: ...

    def poll(self, req: HostedRequest, model: HostedModelConfig) -> HostedRequest: ...

    def materialize(self, req: HostedRequest, *, tenant_id: str, kind: str,
                    mime: str, original_name: str) -> AssetRef: ...

    def verify_webhook(self, headers: dict[str, str], body: bytes) -> bool: ...
