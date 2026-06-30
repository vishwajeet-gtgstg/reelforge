"""Tenant domain entities.

Mirrors the multi-tenant schema in docs/architecture.md §6. Token fields are stored
ENCRYPTED (see crypto.py); plain values never persist.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Plan(str, Enum):
    SELF = "self"  # the bootstrap/testing account
    FREE = "free"
    PRO = "pro"
    SCALE = "scale"


class ConnStatus(str, Enum):
    ACTIVE = "active"
    REVOKED = "revoked"
    EXPIRED = "expired"
    PENDING = "pending"  # awaiting OAuth or App Review


class Tenant(BaseModel):
    tenant_id: str
    name: str = ""
    plan: Plan = Plan.SELF
    feature_flags: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=_utcnow)


class User(BaseModel):
    user_id: str
    tenant_id: str
    email: str = ""
    display_name: str = ""
    created_at: datetime = Field(default_factory=_utcnow)


class Channel(BaseModel):
    channel_id: str
    tenant_id: str
    name: str
    platform: str  # "youtube" | "instagram"
    external_id: str = ""  # YT channel id / IG user id
    timezone: str = "UTC"
    bio_link: str = ""  # for IG link-in-bio CTA
    profile_meta: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=_utcnow)


class OAuthToken(BaseModel):
    token_id: str
    tenant_id: str
    channel_id: str | None = None
    provider: str  # "youtube" | "instagram"
    access_token_enc: str = ""  # AES-GCM ciphertext (base64); empty in Phase 0
    refresh_token_enc: str = ""
    expires_at: datetime | None = None
    scopes: list[str] = Field(default_factory=list)
    refreshed_at: datetime | None = None


class PlatformConnection(BaseModel):
    conn_id: str
    channel_id: str
    tenant_id: str
    oauth_token_id: str
    platform: str
    status: ConnStatus = ConnStatus.PENDING
    app_review_state: str = "not_required"  # "approved" | "pending" | "not_required"
    quota_used_today: int = 0
    quota_reset_at_utc: datetime | None = None
