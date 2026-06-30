"""Bootstrap the user's OWN account (tenant=self) for initial testing.

Seeds: Tenant=self, User=owner, plus YouTube + Instagram channels with PENDING
connections and EMPTY encrypted OAuth tokens. Real OAuth tokens are wired in
Phase 5 (runbooks/oauth-setup.md, runbooks/app-review.md). Until then, publishing
runs through the DryRun publisher, so this is safe to run immediately.

Usage:
    uv run reelforge bootstrap --self
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from reelforge.core.ids import new_id
from reelforge.core.logging import get_logger
from reelforge.tenant.models import (
    Channel,
    ConnStatus,
    OAuthToken,
    PlatformConnection,
    Plan,
    Tenant,
    User,
)
from reelforge.tenant.store import TenantStore

log = get_logger("reelforge.tenant.bootstrap")

SELF_TENANT_ID = "self"
SELF_USER_ID = "self_owner"


def bootstrap_self_account(store: TenantStore, *, owner_email: str = "") -> Tenant:
    """Create or refresh the bootstrap testing account. Idempotent."""
    existing = store.get_tenant(SELF_TENANT_ID)
    tenant = existing or Tenant(
        tenant_id=SELF_TENANT_ID,
        name="Self (testing)",
        plan=Plan.SELF,
        feature_flags={"voiceover": False, "video_gen": False, "auto_publish": False},
    )
    store.upsert_tenant(tenant)

    store.upsert_user(
        User(user_id=SELF_USER_ID, tenant_id=SELF_TENANT_ID, email=owner_email,
             display_name="Owner")
    )

    # Two channels: YouTube + Instagram, both PENDING (no real OAuth yet).
    _ensure_channel(
        store, tenant_id=SELF_TENANT_ID, platform="youtube",
        name="My YouTube", external_id="", bio_link="",
    )
    _ensure_channel(
        store, tenant_id=SELF_TENANT_ID, platform="instagram",
        name="My Instagram", external_id="",
        bio_link="https://linktr.ee/your-handle",  # IG has no caption links -> link-in-bio
    )

    log.info("bootstrap.complete", tenant_id=SELF_TENANT_ID, channels=["youtube", "instagram"])
    return tenant


def _ensure_channel(
    store: TenantStore,
    *,
    tenant_id: str,
    platform: str,
    name: str,
    external_id: str,
    bio_link: str,
) -> None:
    # Idempotent: reuse an existing channel row for this tenant+platform if present.
    existing = [c for c in store.list_channels(tenant_id) if c.platform == platform]
    if existing:
        ch = existing[0]
    else:
        ch = Channel(
            channel_id=new_id("chn"), tenant_id=tenant_id, name=name,
            platform=platform, external_id=external_id, bio_link=bio_link,
        )
    store.upsert_channel(ch)

    # Pending connection + empty token (Phase 0). app_review_state: IG needs review.
    token = OAuthToken(
        token_id=new_id("tok"), tenant_id=tenant_id, channel_id=ch.channel_id,
        provider=platform, access_token_enc="", refresh_token_enc="",
        expires_at=datetime.now(timezone.utc) + timedelta(days=0), scopes=[],
    )
    store.upsert_token(token)

    review_state = "approved" if platform == "youtube" else "not_required"  # YT upload needs no review
    conn = PlatformConnection(
        conn_id=new_id("conn"), channel_id=ch.channel_id, tenant_id=tenant_id,
        platform=platform, status=ConnStatus.PENDING, app_review_state=review_state,
        quota_used_today=0, oauth_token_id=token.token_id,
    )
    store.upsert_connection(conn)
