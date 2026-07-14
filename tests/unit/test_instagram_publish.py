"""Instagram publisher tests (Phase 5.2) — mocked Meta API, no live calls."""

from __future__ import annotations

import pytest

from reelforge.core.types import AssetRef, PublishRequest, Snippet
from reelforge.tenant.crypto import encrypt
from reelforge.tenant.models import ConnStatus


def _ig_post(*, uri: str = "https://cdn.example.com/r.mp4") -> PublishRequest:
    return PublishRequest(
        reel_ref=AssetRef(asset_id="r" * 64, tenant_id="self", kind="reel", mime="video/mp4",
                          width=1080, height=1920, duration_ms=30_000, uri=uri),
        snippet=Snippet(title="T", description="D", tags=["reels"]),
        platform="instagram", privacy="private", hook="h", body="b", bio_link="https://linktr.ee/x",
    )


def _activate_ig(store, settings, *, ig_user_id="1789001", approved=True):
    conn = [c for c in store.list_connections("self") if c.platform == "instagram"][0]
    token = store.get_token(conn.oauth_token_id)
    token.access_token_enc = encrypt("page-token", master_key=settings.tenant.master_key, tenant_id="self")
    token.provider = "instagram"
    store.upsert_token(token)
    ch = [c for c in store.list_channels("self") if c.channel_id == conn.channel_id][0]
    ch.external_id = ig_user_id
    store.upsert_channel(ch)
    conn.oauth_token_id = token.token_id
    conn.status = ConnStatus.ACTIVE
    conn.app_review_state = "approved" if approved else "pending"
    store.upsert_connection(conn)
    return conn


def test_instagram_requires_approved_connection():
    from reelforge.core.errors import NonRetriableError
    from reelforge.publish.instagram import InstagramPublisher
    from reelforge.tenant.bootstrap import bootstrap_self_account
    from reelforge.tenant.store import get_tenant_store

    bootstrap_self_account(get_tenant_store())  # PENDING, not approved
    with pytest.raises(NonRetriableError, match="approved Instagram connection"):
        InstagramPublisher().publish(_ig_post(), tenant_id="self")


def test_instagram_requires_public_https_url():
    from reelforge.core.config import load_config
    from reelforge.core.errors import NonRetriableError
    from reelforge.publish.instagram import InstagramPublisher
    from reelforge.tenant.bootstrap import bootstrap_self_account
    from reelforge.tenant.store import get_tenant_store

    s = load_config()
    store = get_tenant_store(s)
    bootstrap_self_account(store)
    _activate_ig(store, s)
    # internal asset:// uri (no public fileserver) -> must be rejected before any API call
    with pytest.raises(NonRetriableError, match="PUBLIC https video_url"):
        InstagramPublisher().publish(_ig_post(uri="asset://r" + "x" * 63), tenant_id="self")


def test_instagram_publish_mocked_2step(monkeypatch):
    from reelforge.core.config import load_config
    from reelforge.publish import instagram as igmod
    from reelforge.publish.instagram import InstagramPublisher
    from reelforge.tenant.bootstrap import bootstrap_self_account
    from reelforge.tenant.store import get_tenant_store

    s = load_config()
    store = get_tenant_store(s)
    bootstrap_self_account(store)
    _activate_ig(store, s)

    calls = []

    def fake_graph(path, *, data, token):
        calls.append((path, data.get("media_type"), data.get("share_to_feed")))
        return {"id": "creation_1"} if "/media" == path or path.endswith("/media") else {"id": "media_123"}

    monkeypatch.setattr(igmod, "_graph_post", fake_graph)
    # Container finishes processing immediately in the test (no real server-side delay).
    monkeypatch.setattr(igmod, "_container_status", lambda creation_id, *, token: "FINISHED")

    result = InstagramPublisher().publish(_ig_post(), tenant_id="self")
    assert result.external_id == "media_123"
    assert result.status == "published"
    assert result.quota_used == 1
    assert len(calls) == 2  # container + publish
    assert calls[0][1] == "REELS" and calls[0][2] == "true"  # media_type + share_to_feed

    conn = [c for c in store.list_connections("self") if c.platform == "instagram"][0]
    assert conn.quota_used_today == 1
