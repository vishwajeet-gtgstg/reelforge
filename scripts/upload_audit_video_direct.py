#!/usr/bin/env python3
"""Upload a prospect audit video to YouTube as UNLISTED via a DIRECT Google OAuth
flow (self-contained — does not depend on BeelForge's token store).

First run opens a browser to authorize the Gtgstg account (requests offline
access); the token is cached to data/yt_direct_token.json for later runs. This
sidesteps the reelforge token-store refresh glitch entirely.

Usage: uv run python scripts/upload_audit_video_direct.py <video.mp4> ["Title"]
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from google_auth_oauthlib.flow import InstalledAppFlow

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]
CLIENT_SECRET = "client_secret.json"
TOKEN_PATH = Path("data/yt_direct_token.json")


def load_creds() -> Credentials:
    if TOKEN_PATH.exists():
        creds = Credentials.from_authorized_user_info(json.loads(TOKEN_PATH.read_text()), SCOPES)
        if creds.expired and creds.refresh_token:
            creds.refresh(Request())
            TOKEN_PATH.write_text(creds.to_json())
        return creds
    flow = InstalledAppFlow.from_client_secrets_file(CLIENT_SECRET, SCOPES)
    # open_browser=False: PRINT the URL (auto-open is flaky in headless/SSH contexts).
    # Fixed port so the redirect lands on our own listener.
    creds = flow.run_local_server(port=8765, open_browser=False, access_type="offline", prompt="consent")
    TOKEN_PATH.write_text(creds.to_json())
    return creds


def main() -> None:
    if len(sys.argv) < 2:
        sys.exit("usage: upload_audit_video_direct.py <video.mp4> [title]")
    video = Path(sys.argv[1])
    title = (sys.argv[2] if len(sys.argv) > 2 else "Your AI Visibility Audit")[:100]

    creds = load_creds()
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload

    yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
    body = {
        "snippet": {
            "title": title,
            "description": "Kre8on AI Visibility Audit — a personalized 90-second walkthrough. "
            "Book a free call: https://kre8on.com",
            "categoryId": "22",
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
        _s, resp = req.next_chunk()
    vid = resp["id"]
    # Track in a local manifest so weekly cleanup can delete by ID (no readonly scope needed).
    manifest = Path("data/yt_uploads.jsonl")
    with manifest.open("a") as f:
        f.write(
            json.dumps(
                {
                    "video_id": vid,
                    "title": title,
                    "video": video.name,
                    "uploaded_at": datetime.now(timezone.utc).isoformat(),
                }
            )
            + "\n"
        )
    print(f"OK video_id={vid}")
    print(f"watch=https://www.youtube.com/watch?v={vid}")
    print(f"thumb=https://img.youtube.com/vi/{vid}/maxresdefault.jpg")


if __name__ == "__main__":
    main()
