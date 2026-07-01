"""GDELT DOC 2.0 trend source — FREE, no API key, reliable.

Full-text article search for a niche over the last 24h -> top titles as TrendSignals.
https://api.gdeltproject.org/api/v2/doc/doc  (no auth; poll-based; cache 30m).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import httpx

from reelforge.core.types import TrendSignal

_URL = "https://api.gdeltproject.org/api/v2/doc/doc"


def _http_get(params: dict) -> dict:
    """Indirection so tests can monkeypatch the GDELT call."""
    with httpx.Client(timeout=30) as c:
        r = c.get(_URL, params=params, headers={"User-Agent": "ReelForge/0.1"})
    if r.status_code >= 400:
        return {}
    try:
        return r.json()
    except Exception:  # noqa: BLE001
        return {}


def fetch(niche: str, limit: int = 8) -> list[TrendSignal]:
    now = datetime.now(timezone.utc)
    start = (now - timedelta(days=2)).strftime("%Y%m%d%H%M%S")
    params = {
        "query": niche, "mode": "ArtList", "maxrecords": str(limit),
        "sort": "DateDesc", "format": "json", "startdatetime": start,
    }
    data = _http_get(params)
    articles = data.get("articles", []) if isinstance(data, dict) else []
    out: list[TrendSignal] = []
    for a in articles[:limit]:
        title = (a.get("title") or "").strip()
        if not title:
            continue
        out.append(TrendSignal(
            text=title, source="gdelt", url=a.get("url", ""),
            score=round(0.9 - (len(out) * 0.05), 2), fetched_at=now,
        ))
    return out
