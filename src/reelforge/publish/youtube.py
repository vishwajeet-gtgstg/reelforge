"""YouTube publisher — REAL resumable upload (Phase 5.1).

publish() resolves the channel's stored OAuth token (refreshing if expired), uploads via
the YouTube Data API (resumable `videos.insert`), sets the thumbnail, and tracks quota.
It is credential-gated: with no active connection/token it raises a clear error pointing
at `reelforge auth youtube` — the DryRunPublisher remains the default until you've auth'd.

Known platform constraints baked in:
  - Chapters = timestamps in the description (>=3, first at 00:00) — auto-parsed by YT.
  - Shorts = auto-detected (9:16 + <=180s); no separate endpoint.
  - thumbnails.set has a known bug for Shorts (returns 200, doesn't apply) -> we still
    attempt it AND the cover-frame/JPG fallback is prepared upstream (thumbnail agent).
  - End screens/cards are NOT in the API -> manual post-publish checklist (never blocks).
  - videos.insert ~1600 quota units + a hidden uploads/day cap; tracked + surfaced.
"""

from __future__ import annotations

from datetime import datetime, timezone

from reelforge.core.config import load_config
from reelforge.core.errors import AuthRequiredError, NonRetriableError
from reelforge.core.logging import get_logger
from reelforge.core.types import PublishRequest, PublishResult
from reelforge.data.store import get_asset_store
from reelforge.publish.base import Publisher, PublisherError, ValidationIssue
from reelforge.publish.oauth import credentials_from_token, refresh_and_persist
from reelforge.publish.rules import validate_youtube
from reelforge.publish.templating import build_description
from reelforge.tenant.models import ConnStatus
from reelforge.tenant.store import get_tenant_store

log = get_logger("reelforge.publish.youtube")

QUOTA_PER_UPLOAD = 1600


def _build_service(creds):
    """Indirection so tests can monkeypatch the google API client."""
    from googleapiclient.discovery import build

    return build("youtube", "v3", credentials=creds, cache_discovery=False)


def _active_connection(store, tenant_id: str):
    for c in store.list_connections(tenant_id):
        if c.platform == "youtube" and c.status == ConnStatus.ACTIVE:
            return c
    return None


class YouTubePublisher:
    platform = "youtube"

    def can_handle(self, post: PublishRequest) -> bool:
        return post.platform == "youtube"

    def validate(self, post: PublishRequest) -> list[ValidationIssue]:
        return validate_youtube(post)

    def publish(self, post: PublishRequest, *, tenant_id: str) -> PublishResult:
        errors = [i for i in self.validate(post) if i.severity == "error"]
        if errors:
            raise PublisherError("YouTube validation: " + "; ".join(i.message for i in errors))

        settings = load_config()
        store = get_tenant_store(settings)
        conn = _active_connection(store, tenant_id)
        if not conn:
            raise NonRetriableError(
                "No active YouTube connection. Run: reelforge auth youtube --client-secrets <client_secret.json>"
            )
        token = store.get_token(conn.oauth_token_id)
        if not token or not token.access_token_enc:
            raise AuthRequiredError("No YouTube token. Run: reelforge auth youtube ...")

        creds = credentials_from_token(token, settings, tenant_id)
        if (creds.expired or not creds.token) and creds.refresh_token:
            refresh_and_persist(creds, token, store, settings, tenant_id)
        if not creds.token:
            raise AuthRequiredError("YouTube token unusable. Re-run: reelforge auth youtube ...")

        assets = get_asset_store()
        reel_path = assets.get_local(post.reel_ref.asset_id, tenant_id)
        thumb_path = assets.get_local(post.thumb_ref.asset_id, tenant_id) if post.thumb_ref else None

        from googleapiclient.http import MediaFileUpload

        body = {
            "snippet": {
                "title": post.snippet.title,
                "description": build_description(snippet=post.snippet, hook=post.hook, body=post.body),
                "tags": post.snippet.tags,
                "categoryId": post.snippet.category_id,
            },
            "status": {"privacyStatus": "private" if post.schedule_at else post.privacy,
                       "selfDeclaredMadeForKids": False},
        }
        if post.schedule_at:
            body["status"]["publishAt"] = post.schedule_at.replace(tzinfo=timezone.utc).isoformat()

        log.info("youtube.upload_start", asset=post.reel_ref.asset_id[:12], mb=round(reel_path.stat().st_size / 1e6, 2))
        service = _build_service(creds)
        request = service.videos().insert(
            part="snippet,status", body=body,
            media_body=MediaFileUpload(str(reel_path), mimetype="video/mp4", resumable=True),
        )
        resp = None
        while resp is None:
            _status, resp = request.next_chunk()
        video_id = resp["id"]

        if thumb_path:  # attempted even for Shorts (bug-prone); cover-frame fallback is upstream
            try:
                service.thumbnails().set(
                    videoId=video_id,
                    media_body=MediaFileUpload(str(thumb_path), mimetype="image/png"),
                ).execute()
            except Exception as e:  # noqa: BLE001
                log.warning("youtube.thumbnail_failed", error=str(e))

        conn.quota_used_today += QUOTA_PER_UPLOAD
        store.upsert_connection(conn)

        scheduled = bool(post.schedule_at)
        log.info("youtube.published", video_id=video_id, scheduled=scheduled, quota=conn.quota_used_today)
        return PublishResult(
            platform="youtube", external_id=video_id,
            status="scheduled" if scheduled else "published",
            posted_at=datetime.now(timezone.utc), quota_used=QUOTA_PER_UPLOAD,
            detail=f"end-screens/cards are manual (no API) — add in YT Studio",
        )

    def status(self, external_id: str, *, tenant_id: str) -> str:
        raise PublisherError("Phase 5.2: videos.list status check")

    def delete(self, external_id: str, *, tenant_id: str) -> None:
        raise PublisherError("Phase 5.2: videos.delete")
