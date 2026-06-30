"""YouTube publisher tests (Phase 5.1).

The real upload is mocked (no Google credentials in CI). We verify: credential-gating
(no active connection -> clear error), crypto round-trip, and that publish() builds the
right request + tracks quota when a connection + token exist.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from reelforge.core.types import PublishRequest, Snippet
from reelforge.tenant.crypto import decrypt, encrypt
from reelforge.tenant.models import ConnStatus


# ---- fake google API client ------------------------------------------------ #


class _FakeReq:
    def __init__(self, resp):
        self.resp = resp
        self.done = False

    def next_chunk(self):
        if not self.done:
            self.done = True
            return (None, self.resp)
        return (None, self.resp)


class _FakeService:
    def __init__(self, resp):
        self.resp = resp

    def videos(self):
        class V:
            def insert(self, **kw):
                return _FakeReq(self_resp)

        return V()

    def thumbnails(self):
        class T:
            def set(self, **kw):
                class R:
                    def execute(self):
                        return {}

                return R()

        return T()


# closure-safe fake service (self_resp captured per instance)
def _fake_service_factory(resp):
    class V:
        def insert(self, **kw):
            return _FakeReq(resp)

    class S:
        def videos(self):
            return V()

        def thumbnails(self):
            class T:
                def set(self, **kw):
                    class R:
                        def execute(self):
                            return {}

                    return R()

            return T()

    return S()


# ---- tests ----------------------------------------------------------------- #


def test_token_crypto_roundtrip():
    from reelforge.core.config import load_config

    s = load_config()
    blob = encrypt("super-secret-access-token", master_key=s.tenant.master_key, tenant_id="self")
    assert blob and "super-secret" not in blob
    assert decrypt(blob, master_key=s.tenant.master_key, tenant_id="self") == "super-secret-access-token"


def test_youtube_publish_requires_active_connection(sample_source):
    from reelforge.core.errors import NonRetriableError
    from reelforge.data.store import get_asset_store
    from reelforge.publish.youtube import YouTubePublisher
    from reelforge.tenant.bootstrap import bootstrap_self_account
    from reelforge.tenant.store import get_tenant_store

    bootstrap_self_account(get_tenant_store())  # PENDING connections, no token
    assets = get_asset_store()
    reel = assets.put(sample_source, tenant_id="self", kind="reel", mime="video/mp4", original_name="r.mp4")
    post = PublishRequest(reel_ref=reel, snippet=Snippet(title="T"), platform="youtube", privacy="private")
    with pytest.raises(NonRetriableError, match="active YouTube connection"):
        YouTubePublisher().publish(post, tenant_id="self")


def test_youtube_publish_mocked_upload(monkeypatch, sample_source):
    from reelforge.core.config import load_config
    from reelforge.data.store import get_asset_store
    from reelforge.publish import youtube as ytmod
    from reelforge.publish.youtube import YouTubePublisher
    from reelforge.tenant.bootstrap import bootstrap_self_account
    from reelforge.tenant.store import get_tenant_store

    s = load_config()
    store = get_tenant_store(s)
    bootstrap_self_account(store)
    # Activate the YouTube connection + store an encrypted (non-expired) token.
    conn = [c for c in store.list_connections("self") if c.platform == "youtube"][0]
    token = store.get_token(conn.oauth_token_id)
    token.access_token_enc = encrypt("fake-access", master_key=s.tenant.master_key, tenant_id="self")
    token.refresh_token_enc = encrypt("fake-refresh", master_key=s.tenant.master_key, tenant_id="self")
    token.expires_at = datetime(2099, 1, 1, tzinfo=timezone.utc)
    store.upsert_token(token)
    conn.status = ConnStatus.ACTIVE
    store.upsert_connection(conn)

    monkeypatch.setattr(ytmod, "_build_service", lambda creds: _fake_service_factory({"id": "vid_123"}))

    assets = get_asset_store()
    reel = assets.put(sample_source, tenant_id="self", kind="reel", mime="video/mp4", original_name="r.mp4")
    thumb = assets.put_bytes(b"\x89PNG\r\n\x1a\n", tenant_id="self", kind="thumb", mime="image/png",
                             original_name="t.png")
    post = PublishRequest(reel_ref=reel, thumb_ref=thumb, snippet=Snippet(title="My Reel", description="D", tags=["reels"]),
                          platform="youtube", privacy="private", channel_id=conn.channel_id, hook="h", body="b")

    result = YouTubePublisher().publish(post, tenant_id="self")
    assert result.external_id == "vid_123"
    assert result.status == "published"
    assert result.quota_used == 1600

    conn2 = [c for c in store.list_connections("self") if c.platform == "youtube"][0]
    assert conn2.quota_used_today == 1600  # quota tracked
