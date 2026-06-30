"""Real YouTube Analytics retention fetch (Phase 6.2).

GET /v2/reports with metrics=audienceWatchRatio,relativeRetentionPerformance and
dimension=elapsedVideoTimeRatio, filtered to video==<id>. Returns the retention curve that
drives the learning loop. Credential-gated: needs the YouTube OAuth token (yt-analytics
.readonly scope); falls back to None so the agent uses the synthetic snapshot.

Channel-owner only, 24-72h reporting lag, bucketed granularity (see docs/components/agents/
retention_analytics.md).
"""

from __future__ import annotations

import httpx

from reelforge.core.logging import get_logger
from reelforge.core.types import RetentionPoint, RetentionSnapshot

log = get_logger("reelforge.publish.retention_yt")

_URL = "https://youtubeanalytics.googleapis.com/v2/reports"


def _analytics_get(url: str, params: dict, token: str) -> dict:
    """Indirection so tests can monkeypatch the YT Analytics call."""
    r = httpx.get(url, params=params, headers={"Authorization": f"Bearer {token}"}, timeout=60)
    return r.json()


def fetch_retention(creds, video_id: str) -> RetentionSnapshot | None:
    """Fetch the retention curve for a video. Returns None on any failure."""
    from google.auth.transport.requests import Request

    try:
        if (creds.expired or not creds.token) and creds.refresh_token:
            creds.refresh(Request())
        if not creds.token:
            return None
        data = _analytics_get(
            _URL,
            {
                "metrics": "audienceWatchRatio,relativeRetentionPerformance",
                "dimensions": "elapsedVideoTimeRatio",
                "filters": f"video=={video_id}",
                "start-date": "2000-01-01",
                "end-date": "2099-12-31",
                "alt": "json",
            },
            creds.token,
        )
    except Exception as e:  # noqa: BLE001
        log.warning("retention_yt.fetch_failed", video_id=video_id, error=str(e))
        return None

    headers = [h.get("name") for h in data.get("columnHeaders", [])]
    rows = data.get("rows", [])
    if not rows:
        return None

    def col(name: str, row, default=0.0):
        return row[headers.index(name)] if name in headers else default

    curve = [
        RetentionPoint(elapsed_ratio=float(col("elapsedVideoTimeRatio", row)),
                       watch_ratio=float(col("audienceWatchRatio", row)))
        for row in rows
    ]
    rel = float(rows[0][headers.index("relativeRetentionPerformance")]) \
        if "relativeRetentionPerformance" in headers else None
    # Spikes = local maxima above a hold threshold.
    spikes = [(p.elapsed_ratio, p.watch_ratio) for i, p in enumerate(curve)
              if p.watch_ratio >= 0.6 and (i == 0 or curve[i].watch_ratio >= curve[i - 1].watch_ratio)]
    log.info("retention_yt.fetched", video_id=video_id, points=len(curve), spikes=len(spikes))
    return RetentionSnapshot(video_id=video_id, channel_id="", curve=curve,
                             relative_retention=rel, spikes=spikes)
