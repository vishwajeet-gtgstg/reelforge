"""Reddit trend source — PRAW rising/new across niche subreddits (gated).

Needs a Reddit script-app OAuth: REDDIT_CLIENT_ID + REDDIT_CLIENT_SECRET (+ optional
REDDIT_USER_AGENT). Read-only. 100 QPM; non-commercial ToS. Empty list if unconfigured or
praw missing.
"""

from __future__ import annotations

import os

from reelforge.core.types import TrendSignal

# Niche -> subreddits to watch (extend per channel). G4 ships a small map + a generic fallback.
_SUBREDDITS = {
    "finance": ["personalfinance", "financialindependence", "investing"],
    "tech": ["technology", "gadgets", "programming"],
    "fitness": ["fitness", "bodyweightfitness"],
}


def fetch(niche: str, limit: int = 8) -> list[TrendSignal]:
    cid = os.environ.get("REDDIT_CLIENT_ID", "")
    secret = os.environ.get("REDDIT_CLIENT_SECRET", "")
    if not cid or not secret:
        return []  # gated -> agent skips
    try:
        import praw  # type: ignore
    except ImportError:
        return []

    ua = os.environ.get("REDDIT_USER_AGENT", "ReelForge/0.1 by research")
    reddit = praw.Reddit(client_id=cid, client_secret=secret, user_agent=ua)
    subs = _SUBREDDITS.get(niche.lower(), [niche.lower().replace(" ", "")])
    out: list[TrendSignal] = []
    for sub_name in subs:
        try:
            for post in reddit.subreddit(sub_name).rising(limit=max(2, limit // len(subs))):
                out.append(TrendSignal(
                    text=post.title, source="reddit",
                    url=f"https://reddit.com{post.permalink}",
                    score=round(min(0.95, 0.4 + post.score / 1000), 2),
                ))
                if len(out) >= limit:
                    break
        except Exception:  # noqa: BLE001  (private/banned sub, rate limit)
            continue
    return out[:limit]
