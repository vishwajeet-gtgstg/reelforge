"""Trend research sources (free + gated). Each module exposes ``fetch(niche, limit)``.

- gdelt: GDELT DOC 2.0 full-text (FREE, no key, reliable) — primary real source.
- reddit: PRAW rising/new (gated on REDDIT_CLIENT_ID/SECRET).
- youtube: YouTube Data API mostPopular (gated on YOUTUBE_API_KEY).

All return ``list[TrendSignal]`` (empty on any failure — never raises out of the agent).
"""
