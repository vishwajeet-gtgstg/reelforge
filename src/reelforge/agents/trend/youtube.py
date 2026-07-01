"""YouTube Data API trend source — mostPopular by niche category (gated on API key).

GET videos.list chart=mostPopular (1 quota unit) + duration filter <=180s for Shorts shape.
Needs YOUTUBE_API_KEY (a simple API key, separate from OAuth). Empty list if unconfigured.
"""

from __future__ import annotations

import os
import re

from reelforge.core.types import TrendSignal

# Niche -> YouTube videoCategoryId (US). Extend as needed.
_CATEGORIES = {"finance": "22", "tech": "28", "fitness": "26", "entertainment": "24", "music": "10"}


def _parse_duration(iso: str) -> int:
    m = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso or "")
    if not m:
        return 0
    h, mi, s = (int(x) if x else 0 for x in m.groups())
    return h * 3600 + mi * 60 + s


def fetch(niche: str, limit: int = 8) -> list[TrendSignal]:
    key = os.environ.get("YOUTUBE_API_KEY", "")
    if not key:
        return []  # gated
    try:
        from googleapiclient.discovery import build
    except ImportError:
        return []

    cat = _CATEGORIES.get(niche.lower(), "22")
    yt = build("youtube", "v3", developerKey=key, cache_discovery=False)
    resp = yt.videos().list(
        part="snippet,contentDetails", chart="mostPopular", regionCode="US",
        videoCategoryId=cat, maxResults=min(limit * 2, 20),
    ).execute()
    out: list[TrendSignal] = []
    for item in resp.get("items", []):
        if _parse_duration(item.get("contentDetails", {}).get("duration", "PT0S")) > 180:
            continue  # keep short-form-shaped
        title = item.get("snippet", {}).get("title", "").strip()
        if not title:
            continue
        vid = item.get("id", "")
        out.append(TrendSignal(
            text=title, source="youtube", url=f"https://youtu.be/{vid}",
            score=round(0.9 - (len(out) * 0.05), 2),
        ))
        if len(out) >= limit:
            break
    return out
