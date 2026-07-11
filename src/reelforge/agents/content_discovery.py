"""ContentDiscoveryAgent: scans trends → decides what to make today.

Multi-source: YouTube trending + Reddit + Last.fm → combined into ContentIdeas.
Each idea specifies: what to download, what mood, what format, what song.
"""

from __future__ import annotations

from reelforge.core.logging import get_logger

log = get_logger("reelforge.agents.content_discovery")

# Content types the agent can produce
_SOURCES = {
    "bollywood": {"queries": ["Bollywood emotional scene HD", "Bollywood climax scene", "Hindi movie sad scene"],
                 "subreddits": ["bollywood", "BollyBlindsNGossip"], "moods": ["sad", "romantic"]},
    "tollywood": {"queries": ["Tollywood emotional scene", "Telugu movie powerful scene"],
                 "subreddits": ["tollywood"], "moods": ["motivational", "sad"]},
    "hollywood": {"queries": ["Hollywood emotional scene HD", "Movie best moment cinematic"],
                 "subreddits": ["movies", "Cinemagraphs"], "moods": ["sad", "motivational"]},
    "anime": {"queries": ["Naruto sad scene", "One Piece emotional moment", "Anime sacrifice scene HD"],
              "subreddits": ["anime", "Naruto"], "moods": ["sad", "motivational"]},
    "web_series": {"queries": ["Sacred Games best scene", "Mirzapur emotional scene"],
                  "subreddits": ["india", "bollywood"], "moods": ["sad", "energetic"]},
}


class ContentIdea:
    """A content idea: what to download + what mood + what format."""
    def __init__(self, data: dict):
        self.source_type = data.get("source_type", "bollywood")
        self.content_query = data.get("content_query", "")
        self.song_query = data.get("song_query", "")
        self.mood = data.get("mood", "sad")
        self.format = data.get("format", "song_only")  # song_only | voiceover | both
        self.target_duration_ms = data.get("target_duration_ms", 20000)
        self.trend_score = data.get("trend_score", 50)  # 0-100
        self.title_hint = data.get("title_hint", "")


class ContentDiscoveryAgent:
    """Scans trends → produces ranked ContentIdeas."""

    def discover(self, ctx, niche: str | None = None, limit: int = 5) -> list[ContentIdea]:
        import os
        ideas: list[ContentIdea] = []

        # YouTube trending (if API key set)
        yt_key = os.environ.get("YOUTUBE_API_KEY", "")
        if yt_key:
            ideas.extend(self._discover_youtube(yt_key, limit))

        # Reddit (if creds set)
        if os.environ.get("REDDIT_CLIENT_ID"):
            ideas.extend(self._discover_reddit(limit))

        # Fallback: use curated sources
        if not ideas:
            ideas = self._discover_curated(niche, limit)

        # Rank by trend_score
        ideas.sort(key=lambda x: x.trend_score, reverse=True)
        log.info("content_discovery.done", found=len(ideas), top=ideas[0].content_query[:40] if ideas else "(none)")
        return ideas[:limit]

    def _discover_youtube(self, api_key: str, limit: int) -> list[ContentIdea]:
        import httpx
        ideas = []
        for source, config in _SOURCES.items():
            for query in config["queries"][:1]:
                try:
                    r = httpx.get("https://www.googleapis.com/youtube/v3/search",
                        params={"key": api_key, "part": "snippet", "q": query,
                                "type": "video", "maxResults": 3, "order": "viewCount",
                                "videoDuration": "short"},
                        timeout=15)
                    if r.status_code >= 400:
                        continue
                    items = r.json().get("items", [])
                    for item in items[:1]:
                        title = item.get("snippet", {}).get("title", query)
                        for mood in config["moods"][:1]:
                            ideas.append(ContentIdea({
                                "source_type": source,
                                "content_query": f"{title} scene HD",
                                "song_query": f"{source} {mood} song",
                                "mood": mood,
                                "format": "song_only",
                                "target_duration_ms": 20000,
                                "trend_score": 60 + len(items),
                                "title_hint": title[:60],
                            }))
                except Exception:
                    continue
            if len(ideas) >= limit:
                break
        return ideas

    def _discover_reddit(self, limit: int) -> list[ContentIdea]:
        try:
            from reelforge.agents.trend.reddit import fetch
            for source, config in _SOURCES.items():
                for sub in config["subreddits"][:1]:
                    signals = fetch(sub, limit=2)
                    for s in signals[:1]:
                        return [ContentIdea({
                            "source_type": source,
                            "content_query": f"{s.text[:40]} scene",
                            "song_query": f"{source} trending song",
                            "mood": config["moods"][0],
                            "trend_score": int(s.score * 100) if s.score < 1 else 70,
                            "title_hint": s.text[:60],
                        })]
        except Exception:
            pass
        return []

    def _discover_curated(self, niche: str | None, limit: int) -> list[ContentIdea]:
        """Fallback: use predefined trending content ideas."""
        curated = [
            ContentIdea({"source_type": "bollywood", "content_query": "Animal movie emotional scene HD",
                        "song_query": "Hua Main Animal song", "mood": "sad", "trend_score": 65}),
            ContentIdea({"source_type": "anime", "content_query": "Naruto Jiraiya death scene HD",
                        "song_query": "sad anime OST", "mood": "sad", "trend_score": 60}),
            ContentIdea({"source_type": "bollywood", "content_query": "Kabir Singh emotional scene HD",
                        "song_query": "Bekhayali song", "mood": "sad", "trend_score": 55}),
            ContentIdea({"source_type": "tollywood", "content_query": "KGF powerful scene HD",
                        "song_query": "motivational background music", "mood": "motivational", "trend_score": 58}),
        ]
        return curated[:limit]
