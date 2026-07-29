#!/usr/bin/env python3
"""Weekly cleanup — delete audit videos older than N days from the Gtgstg channel.

Identifies Kre8on audit uploads by the description marker ("Kre8on AI Visibility
Audit") set by upload_audit_video.py, and deletes those older than --days
(default 7). Run weekly via cron/launchd. Reuses the stored YouTube token.

Usage:
  uv run python scripts/youtube_cleanup.py [--days 7] [--dry-run]
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request

SCOPES = ["https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/youtube.readonly"]
TOKEN_PATH = Path(__file__).resolve().parent.parent / "data" / "yt_direct_token.json"
MARKER = "Kre8on AI Visibility Audit"


def load_creds() -> Credentials:
    if not TOKEN_PATH.exists():
        raise SystemExit("No cached YouTube token. Run upload_audit_video_direct.py once to authorize.")
    creds = Credentials.from_authorized_user_info(json.loads(TOKEN_PATH.read_text()), SCOPES)
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        TOKEN_PATH.write_text(creds.to_json())
    return creds


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    cutoff = datetime.now(timezone.utc) - timedelta(days=args.days)

    creds = load_creds()
    from googleapiclient.discovery import build
    from googleapiclient.errors import HttpError

    yt = build("youtube", "v3", credentials=creds, cache_discovery=False)

    # Manifest-based: delete audit uploads older than --days by ID (no readonly
    # scope needed — videos.delete works with youtube.upload). upload_audit_video_direct.py
    # appends each upload to data/yt_uploads.jsonl.
    manifest_path = Path(__file__).resolve().parent.parent / "data" / "yt_uploads.jsonl"
    if not manifest_path.exists():
        print("nothing to clean (no upload manifest yet).")
        return
    kept: list[str] = []
    stale: list[tuple[str, str]] = []
    for line in manifest_path.read_text().splitlines():
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
        except Exception:
            continue
        try:
            age = datetime.fromisoformat(rec["uploaded_at"])
        except Exception:
            kept.append(line)
            continue
        if age < cutoff:
            stale.append((rec["video_id"], rec.get("title", "")[:50]))
        else:
            kept.append(line)

    if not stale:
        print(f"nothing to clean (0 audit uploads older than {args.days}d).")
        return
    print(f"{len(stale)} upload(s) older than {args.days}d:")
    for vid, title in stale:
        print(f"  stale: {vid}  {title}")
    if args.dry_run:
        print("[dry-run] would delete the above.")
        return
    deleted = 0
    for vid, _title in stale:
        try:
            yt.videos().delete(id=vid).execute()
            print(f"  deleted {vid}")
            deleted += 1
        except HttpError as e:
            print(f"  failed {vid}: {e}")
            kept.append(json.dumps({"video_id": vid, "title": _title, "uploaded_at": datetime.now(timezone.utc).isoformat(), "delete_failed": str(e)[:80]}))
    # rewrite the manifest keeping non-stale + any that failed to delete.
    manifest_path.write_text("\n".join(kept) + "\n")
    print(f"done: deleted {deleted}/{len(stale)}.")


def sys_exit(msg: str) -> None:
    raise SystemExit(msg)


if __name__ == "__main__":
    main()
