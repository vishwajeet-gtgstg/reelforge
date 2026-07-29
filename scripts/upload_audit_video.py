#!/usr/bin/env python3
"""Upload a single prospect audit video to YouTube as UNLISTED (Gtgstg channel).

Reuses BeelForge's stored YouTube OAuth token (no new auth). Prints the durable
watch URL + thumbnail URL. This is the reusable upload step the audit pipeline
calls per prospect; weekly cleanup (scripts/youtube_cleanup.py) removes old ones.

Usage:
  uv run python scripts/upload_audit_video.py <video.mp4> ["Title"]
"""
from __future__ import annotations

import sys
from pathlib import Path

from reelforge.core.config import load_config
from reelforge.publish.oauth import credentials_from_token, refresh_and_persist
from reelforge.tenant.models import ConnStatus
from reelforge.tenant.store import get_tenant_store

TENANT = "self"


def main() -> None:
    if len(sys.argv) < 2:
        sys.exit("usage: upload_audit_video.py <video.mp4> [title]")
    video = Path(sys.argv[1])
    if not video.exists():
        sys.exit(f"video not found: {video}")
    title = (sys.argv[2] if len(sys.argv) > 2 else "Your AI Visibility Audit")[:100]

    settings = load_config()
    store = get_tenant_store(settings)
    conn = next(
        (c for c in store.list_connections(TENANT) if c.platform == "youtube" and c.status == ConnStatus.ACTIVE),
        None,
    )
    if not conn:
        sys.exit("No active YouTube connection. Run: reelforge auth youtube --client-secrets client_secret.json")
    token = store.get_token(conn.oauth_token_id)
    if not token or not token.access_token_enc:
        sys.exit("No usable YouTube token. Re-run: reelforge auth youtube ...")

    creds = credentials_from_token(token, settings, TENANT)
    if (creds.expired or not creds.token) and creds.refresh_token:
        refresh_and_persist(creds, token, store, settings, TENANT)
    if not creds.token:
        sys.exit("YouTube token unusable. Re-run: reelforge auth youtube ...")

    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload

    yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
    body = {
        "snippet": {
            "title": title,
            "description": "Kre8on AI Visibility Audit — a personalized 90-second walkthrough. "
            "Book a free call: https://kre8on.com",
            "categoryId": "22",  # People & Blogs
        },
        "status": {"privacyStatus": "unlisted", "selfDeclaredMadeForKids": False},
    }
    print(f"uploading {video.name} ({round(video.stat().st_size / 1e6, 2)} MB) as unlisted...", flush=True)
    req = yt.videos().insert(
        part="snippet,status",
        body=body,
        media_body=MediaFileUpload(str(video), mimetype="video/mp4", resumable=True),
    )
    resp = None
    while resp is None:
        _status, resp = req.next_chunk()
    vid = resp["id"]
    conn.quota_used_today = (conn.quota_used_today or 0) + 1600
    store.upsert_connection(conn)
    print(f"OK video_id={vid}")
    print(f"watch=https://www.youtube.com/watch?v={vid}")
    print(f"thumb=https://img.youtube.com/vi/{vid}/maxresdefault.jpg")


if __name__ == "__main__":
    main()
