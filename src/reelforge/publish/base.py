"""Publisher interface and shared types.

A Publisher takes a PublishRequest (a finished reel + snippet + schedule) and
returns a PublishResult. The interface is identical across platforms and the
dry-run impl, so the orchestrator selects one per (platform, dry_run) and the
call site never changes. validate() runs the platform's REAL pre-flight rules
(regardless of dry-run) so problems surface before any bytes move.
"""

from __future__ import annotations

from typing import Protocol

from pydantic import BaseModel

from reelforge.core.types import PublishRequest, PublishResult


class ValidationIssue(BaseModel):
    field: str
    message: str
    severity: str = "error"  # "error" | "warning"


class PublisherError(Exception):
    """A publisher rejected or failed the request (non-retriable unless subclassed)."""


class Publisher(Protocol):
    platform: str

    def can_handle(self, post: PublishRequest) -> bool: ...

    def validate(self, post: PublishRequest) -> list[ValidationIssue]:
        """Pre-flight checks against the platform's hard rules (pure logic)."""
        ...

    def publish(self, post: PublishRequest, *, tenant_id: str) -> PublishResult: ...

    def status(self, external_id: str, *, tenant_id: str) -> str: ...

    def delete(self, external_id: str, *, tenant_id: str) -> None: ...
