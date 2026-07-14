"""TMDB movie scene provider — high-rated emotional movies + trailer clips.

TMDB API (free for non-commercial). Discovers high-rated movies by mood/genre/keywords,
fetches trailer YouTube IDs (legally available promotional content), optionally downloads
trailer clips for composition.

Config: TMDB_API_KEY in .env (free from themoviedb.org/settings/api)
"""

from __future__ import annotations

import os

import httpx

from reelforge.core.errors import NonRetriableError
from reelforge.core.logging import get_logger
from reelforge.core.types import SceneRef
from reelforge.generate.mood_loader import MoodConfig, load_mood

log = get_logger("reelforge.providers.movies_tmdb")

_BASE = "https://api.themoviedb.org/3"


class TMDBMovieProvider:
    """TMDB API → high-rated movies matching a mood, with trailer clips."""

    def __init__(self) -> None:
        self._api_key: str = os.environ.get("TMDB_API_KEY", "")

    def discover_scenes(self, mood: str, mood_config: MoodConfig | None = None,
                       limit: int = 5) -> list[SceneRef]:
        if not self._api_key:
            raise NonRetriableError("TMDB_API_KEY not set")
        if not mood_config:
            mood_config = load_mood(mood) or MoodConfig({})

        # Build discover query: CURRENT (2023+) trending films matching mood genres — not
        # all-time classics (the old query returned DDLJ-1995 etc.). Sort by popularity for
        # "trending now", with a recent release-date floor.
        genres = ",".join(str(g) for g in (mood_config.tmdb_genres or [18]))
        params = {
            "api_key": self._api_key,
            "with_genres": genres,
            "vote_average.gte": 7.0,
            "vote_count.gte": 300,
            "primary_release_date.gte": "2023-01-01",  # current movies, not classics
            "sort_by": "popularity.desc",               # trending now
            "language": "hi-IN",  # Hindi-language films first
            "page": 1,
        }
        r = httpx.get(f"{_BASE}/discover/movie", params=params, timeout=20)
        if r.status_code >= 400:
            # Fallback: English language
            params["language"] = "en-US"
            r = httpx.get(f"{_BASE}/discover/movie", params=params, timeout=20)
            if r.status_code >= 400:
                raise NonRetriableError(f"TMDB error {r.status_code}: {r.text[:200]}")

        movies = r.json().get("results", [])[:limit * 2]
        scenes: list[SceneRef] = []

        for movie in movies:
            movie_id = movie.get("id")
            title = movie.get("title", "")
            rating = movie.get("vote_average", 0)

            # Get trailer
            trailer_url = ""
            if movie_id:
                vr = httpx.get(f"{_BASE}/movie/{movie_id}/videos",
                               params={"api_key": self._api_key}, timeout=15)
                if vr.status_code < 400:
                    for vid in vr.json().get("results", []):
                        if vid.get("type") == "Trailer" and vid.get("site") == "YouTube":
                            trailer_url = f"https://www.youtube.com/watch?v={vid['key']}"
                            break

            # Extract emotional keywords from overview
            overview = movie.get("overview", "").lower()
            matched_kw = [kw for kw in mood_config.tmdb_keywords if kw in overview]

            scenes.append(SceneRef(
                movie_title=title,
                rating=rating,
                trailer_url=trailer_url,
                emotional_keywords=matched_kw or mood_config.tmdb_keywords[:2],
                duration_s=30,  # estimated clip duration
            ))
            if len(scenes) >= limit:
                break

        log.info("tmdb.discover", mood=mood, found=len(scenes),
                 top=scenes[0].movie_title if scenes else "(none)")
        return scenes
