"""Instagram publisher — REAL 2-step Reels publish via the Meta Graph API (Phase 5.2).

Flow (Content Publishing API):
  1. POST /{ig-user-id}/media  (media_type=REELS, PUBLIC https video_url, caption,
     cover_url, share_to_feed=true) -> creation_id
  2. POST /{ig-user-id}/media_publish?creation_id= -> published

Credential-gated: needs an approved connection (Business/Creator account + FB Page +
Meta App Review for `instagram_content_publish`) and a stored Page access token. The
video URL MUST be public+downloadable (AssetStore signed_url(public=True), behind
cloudflared in dev). Until approved, the selector falls back to DryRunPublisher.
"""

from __future__ import annotations

import os
import time
from datetime import datetime, timezone

import httpx

from reelforge.core.config import load_config
from reelforge.core.errors import AuthRequiredError, NonRetriableError
from reelforge.core.logging import get_logger
from reelforge.core.types import PublishRequest, PublishResult
from reelforge.publish.base import Publisher, PublisherError, ValidationIssue
from reelforge.publish.rules import validate_instagram
from reelforge.publish.templating import build_caption
from reelforge.tenant.models import ConnStatus
from reelforge.tenant.store import get_tenant_store

log = get_logger("reelforge.publish.instagram")

GRAPH_VERSION = "v21.0"
GRAPH_BASE = f"https://graph.facebook.com/{GRAPH_VERSION}"
QUOTA_PER_POST = 1  # IG counts posts; 100/rolling 24h


def _graph_post(path: str, *, data: dict, token: str) -> dict:
    """Indirection so tests can monkeypatch the Meta API call."""
    r = httpx.post(f"{GRAPH_BASE}{path}", data={**data, "access_token": token}, timeout=120)
    try:
        body = r.json()
    except Exception:  # noqa: BLE001
        body = {}
    if r.status_code >= 400 or "error" in body:
        raise NonRetriableError(f"Instagram API error ({r.status_code}): {body.get('error', body)}")
    return body


def _container_status(creation_id: str, *, token: str) -> str | None:
    """Poll a media container's processing status_code (IN_PROGRESS/FINISHED/ERROR).

    Indirection so tests can monkeypatch the Meta API call without waiting on the
    real server-side processing delay.
    """
    try:
        return httpx.get(
            f"{GRAPH_BASE}/{creation_id}",
            params={"fields": "status_code", "access_token": token},
            timeout=30,
        ).json().get("status_code")
    except Exception:  # noqa: BLE001
        return None


def _approved_connection(store, tenant_id: str):
    for c in store.list_connections(tenant_id):
        if c.platform == "instagram" and c.status == ConnStatus.ACTIVE and c.app_review_state == "approved":
            return c
    return None


class InstagramPublisher:
    platform = "instagram"

    def can_handle(self, post: PublishRequest) -> bool:
        return post.platform == "instagram"

    def validate(self, post: PublishRequest) -> list[ValidationIssue]:
        return validate_instagram(post)

    def publish(self, post: PublishRequest, *, tenant_id: str) -> PublishResult:
        errors = [i for i in self.validate(post) if i.severity == "error"]
        if errors:
            raise PublisherError("Instagram validation: " + "; ".join(i.message for i in errors))

        settings = load_config()
        store = get_tenant_store(settings)
        conn = _approved_connection(store, tenant_id)
        if not conn:
            raise NonRetriableError(
                "No approved Instagram connection. Complete Meta App Review and run: "
                "reelforge auth instagram --token <page_token> --ig-user-id <id> --approved"
            )
        token = store.get_token(conn.oauth_token_id)
        if not token or not token.access_token_enc:
            raise AuthRequiredError("No Instagram Page token. Run: reelforge auth instagram ...")

        from reelforge.tenant.crypto import decrypt

        page_token = decrypt(token.access_token_enc, master_key=settings.tenant.master_key, tenant_id=tenant_id)

        # IG user id is stored on the channel (external_id).
        channel = next((c for c in store.list_channels(tenant_id) if c.channel_id == conn.channel_id), None)
        ig_user_id = channel.external_id if channel else ""
        if not ig_user_id:
            raise NonRetriableError("No ig-user-id on the Instagram channel (set via --ig-user-id).")

        # Meta fetches the video server-side and needs a PUBLIC https URL.
        # asset:// (local store) and ephemeral tunnels are mirrored onto fal's
        # fast CDN first (FAL_KEY gated) — no cloudflared/fileserver required.
        video_url = post.reel_ref.uri or ""
        fal_key = os.environ.get("FAL_KEY", "")
        flaky = (
            not video_url.startswith("https://")
            or "trycloudflare" in video_url
            or video_url.startswith("http://127.0.0.1")
            or video_url.startswith("http://localhost")
        )
        if fal_key and flaky:
            try:
                from reelforge.data.store import get_asset_store
                from reelforge.providers.hosted.fal import FalAdapter

                local = get_asset_store().get_local(post.reel_ref.asset_id, tenant_id)
                video_url = FalAdapter(fal_key).upload(str(local))
                log.info("instagram.fal_cdn_mirror", url=video_url[:60])
            except Exception as e:  # noqa: BLE001
                log.warning("instagram.fal_cdn_mirror_failed", error=str(e)[:120])
        if not video_url.startswith("https://"):
            raise NonRetriableError(
                "Instagram needs a PUBLIC https video_url (no FAL_KEY / mirror failed). "
                "Set FAL_KEY, or run the fileserver behind cloudflared and set "
                "REELFORGE__FILESERVER__PUBLIC_BASE_URL."
            )

        caption = build_caption(snippet=post.snippet, hook=post.hook, body=post.body, bio_link=post.bio_link)
        cover_url = None
        if post.thumb_ref:
            tu = str(post.thumb_ref.uri)
            if tu.startswith("https://") and "trycloudflare" not in tu:
                cover_url = tu
            elif fal_key:  # mirror the styled cover too (Meta rejects non-https covers)
                try:
                    from reelforge.data.store import get_asset_store
                    from reelforge.providers.hosted.fal import FalAdapter

                    local = get_asset_store().get_local(post.thumb_ref.asset_id, tenant_id)
                    cover_url = FalAdapter(fal_key).upload(str(local), mime="image/jpeg")
                except Exception:  # noqa: BLE001
                    cover_url = None

        log.info("instagram.container_start", ig_user_id=ig_user_id, video_url=video_url[:60])
        step1 = _graph_post(
            f"/{ig_user_id}/media",
            data={"media_type": "REELS", "video_url": video_url, "caption": caption,
                  "share_to_feed": "true", **({"cover_url": cover_url} if cover_url else {})},
            token=page_token,
        )
        creation_id = step1.get("id")
        if not creation_id:
            raise NonRetriableError(f"Instagram did not return a creation_id: {step1}")

        # Meta processes the video server-side after container creation. We must poll
        # the container's status_code until it is FINISHED before calling media_publish,
        # else it fails with "Media ID is not available" (OAuthException code 9007 /
        # subcode 2207027, "media is not ready to publish, please wait a moment").
        status = None
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            status = _container_status(creation_id, token=page_token)
            log.info("instagram.container_status", creation_id=creation_id, status=status)
            if status == "FINISHED":
                break
            if status == "ERROR":
                raise NonRetriableError(
                    f"Instagram container processing failed: {creation_id} (status=ERROR)"
                )
            time.sleep(5)
        else:
            raise NonRetriableError(
                f"Instagram container did not finish processing in time: {creation_id}"
            )

        step2 = _graph_post(f"/{ig_user_id}/media_publish", data={"creation_id": creation_id}, token=page_token)
        media_id = step2.get("id")

        conn.quota_used_today += QUOTA_PER_POST
        store.upsert_connection(conn)
        log.info("instagram.published", media_id=media_id, quota=conn.quota_used_today)
        return PublishResult(
            platform="instagram", external_id=media_id, status="published",
            posted_at=datetime.now(timezone.utc), quota_used=QUOTA_PER_POST,
            detail="caption has no clickable links — CTA uses link-in-bio",
        )

    def status(self, external_id: str, *, tenant_id: str) -> str:
        raise PublisherError("Phase 5.3: media status check")

    def delete(self, external_id: str, *, tenant_id: str) -> None:
        raise PublisherError("Phase 5.3: media delete")
