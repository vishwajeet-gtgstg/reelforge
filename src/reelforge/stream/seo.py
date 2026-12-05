"""SEO helpers: trend-keyword fetch (daily-cached) + description/pinned-comment builders."""

from __future__ import annotations

import json
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

from reelforge.core.logging import get_logger

log = get_logger("reelforge.stream.seo")

_REPO = Path(__file__).resolve().parents[3]
CACHE = _REPO / "data/stream/trend_cache.json"


def trend_keywords(max_items: int = 10) -> list[str]:
    """Top-viewed GTA 6 video titles from the last 7 days (100 quota units, cached daily).
    Falls back to [] on any failure — SEO must never break the pipeline."""
    today = datetime.now(timezone.utc).strftime("%F")
    if CACHE.exists():
        try:
            c = json.loads(CACHE.read_text())
            if c.get("day") == today:
                return c.get("titles", [])[:max_items]
        except Exception:  # noqa: BLE001
            pass
    try:
        from reelforge.stream.live_watch import _service

        svc, _ = _service()
        after = (datetime.now(timezone.utc) - timedelta(days=7)
                 ).strftime("%Y-%m-%dT%H:%M:%SZ")
        res = svc.search().list(part="snippet", q="GTA 6", type="video",
                                order="viewCount", publishedAfter=after,
                                maxResults=max_items, regionCode="IN").execute()
        titles = [i["snippet"]["title"] for i in res.get("items", []) if i]
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        CACHE.write_text(json.dumps({"day": today, "titles": titles}, ensure_ascii=False))
        log.info("seo.trends_fetched", n=len(titles))
        return titles
    except Exception as e:  # noqa: BLE001
        log.warning("seo.trends_failed", error=str(e)[:120])
        return []


def seo_description(meta: dict, vod: dict | None = None) -> str:
    """Full Shorts description: hook, body, CTA, hashtags."""
    tags = " ".join(f"#{t.replace(' ', '')}" for t in (meta.get("hashtags") or [])[:5])
    lines = [
        (meta.get("description") or meta.get("title", "")).strip(),
        "",
        "🎮 New GTA 6 Shorts daily — SUBSCRIBE so you don't miss the next one 🔔",
    ]
    if vod and vod.get("url"):
        lines += ["", f"▶️ Full stream VOD: {vod['url']}"]
    if tags:
        lines += ["", tags]
    return "\n".join(lines)[:4800]


def pinned_comment(meta: dict) -> str:
    tags = " ".join(f"#{t.replace(' ', '')}" for t in (meta.get("hashtags") or [])[:3])
    return (f"🔥 Which moment was your favorite? Comment below 👇 {tags}\n"
            f"SUBSCRIBE — GTA 6 Shorts every day from the streams 🎬")[:900]
