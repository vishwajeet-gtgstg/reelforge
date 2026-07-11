"""Instagram Reels insights — fetch performance metrics via Graph API v22.0+.

Pulls: views, reach, likes, comments, saves, shares, total_interactions.
Note: Graph API v22.0 (Jan 2025) replaced 'plays'/'video_views'/'impressions' with 'views'.
'watch_time' is no longer available at media level. 'reach' may deprecate ~June 2026.
"""

from __future__ import annotations

import httpx

from reelforge.core.logging import get_logger

log = get_logger("reelforge.publish.ig_insights")

_GRAPH = "https://graph.facebook.com/v22.0"

# The metrics available for Reels media (Graph API v22.0+)
_REEL_METRICS = "views,reach,likes,comments,saves,shares,total_interactions"


def fetch_reel_insights(media_id: str, access_token: str) -> dict:
    """Fetch Reel insights from Instagram Graph API.

    Returns dict with: views, reach, likes, comments, saves, shares, total_interactions.
    Empty dict on failure (never raises — feedback loop is advisory).
    """
    if not media_id or not access_token:
        return {}
    try:
        r = httpx.get(
            f"{_GRAPH}/{media_id}/insights",
            params={"metric": _REEL_METRICS, "access_token": access_token},
            timeout=30,
        )
        if r.status_code >= 400:
            log.warning("ig_insights.error", status=r.status_code, text=r.text[:200])
            return {}
        data = r.json()
        # Parse the API's nested data[] format into a flat dict
        result = {}
        for item in data.get("data", []):
            name = item.get("name", "")
            values = item.get("values", [])
            if values:
                result[name] = values[0].get("value", 0)
        log.info("ig_insights.fetched", media_id=media_id[:16],
                 views=result.get("views"), saves=result.get("saves"),
                 shares=result.get("shares"))
        return result
    except Exception as e:  # noqa: BLE001
        log.warning("ig_insights.failed", error=str(e))
        return {}
