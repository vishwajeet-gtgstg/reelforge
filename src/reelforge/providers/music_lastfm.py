"""Last.fm music discovery provider — FREE alternative to Spotify (no Premium needed).

Last.fm API is free for commercial + non-commercial use. Uses tags (sad, motivational,
romantic, energetic) to find trending tracks. No audio-features (valence/energy) like
Spotify, but tag-based mood matching works well for discovery.

Config: LASTFM_API_KEY in .env (free from last.fm/api/account/create)
"""

from __future__ import annotations

import os

import httpx

from reelforge.core.errors import NonRetriableError
from reelforge.core.logging import get_logger
from reelforge.core.types import TrackRef
from reelforge.generate.mood_loader import load_mood

log = get_logger("reelforge.providers.music_lastfm")

_BASE = "https://ws.audioscrobbler.com/2.0/"

# Mood → Last.fm tag mapping
_MOOD_TAGS = {
    "sad": ["sad", "melancholy", "emotional", "breakup", "heartbreak"],
    "motivational": ["motivational", "inspirational", "uplifting", "hype", "hustle"],
    "romantic": ["romantic", "love songs", "slow jams", "valentine"],
    "energetic": ["party", "dance", "workout", "electronic", "high energy"],
}


class LastFmMusicProvider:
    """Last.fm API → mood-tagged trending tracks. Free, no Premium."""

    def __init__(self) -> None:
        self._api_key: str = os.environ.get("LASTFM_API_KEY", "")

    def discover(self, mood: str, limit: int = 10) -> list[TrackRef]:
        if not self._api_key:
            raise NonRetriableError("LASTFM_API_KEY not set (free from last.fm/api/account/create)")

        mood_config = load_mood(mood)
        tags = _MOOD_TAGS.get(mood, [mood])
        all_tracks: list[TrackRef] = []
        seen = set()

        for tag in tags[:3]:  # try top 3 tags for this mood
            r = httpx.get(_BASE, params={
                "method": "tag.gettoptracks",
                "tag": tag,
                "api_key": self._api_key,
                "format": "json",
                "limit": min(limit, 15),
            }, timeout=20)
            if r.status_code >= 400:
                continue
            tracks = r.json().get("tracks", {}).get("track", [])
            for t in tracks:
                name = t.get("name", "")
                artist = t.get("artist", {}).get("name", "") if isinstance(t.get("artist"), dict) else str(t.get("artist", ""))
                key = (name.lower(), artist.lower())
                if key in seen or not name:
                    continue
                seen.add(key)

                # Estimate BPM + mood fit from tags
                bpm = self._guess_bpm(tag)
                valence, energy = self._mood_to_features(mood, tag)

                all_tracks.append(TrackRef(
                    name=name,
                    artist=artist,
                    preview_url="",  # Last.fm doesn't provide previews
                    bpm=bpm,
                    valence=valence,
                    energy=energy,
                    mood=mood,
                ))
            if len(all_tracks) >= limit:
                break

        log.info("lastfm.discover", mood=mood, found=len(all_tracks), tags=tags[:3],
                 top=all_tracks[0].name if all_tracks else "(none)")
        return all_tracks[:limit]

    def _guess_bpm(self, tag: str) -> float:
        """Rough BPM estimate from tag."""
        if tag in ("party", "dance", "workout", "electronic", "high energy", "hype"):
            return 128.0
        if tag in ("motivational", "inspirational", "uplifting", "hustle"):
            return 100.0
        if tag in ("sad", "melancholy", "emotional", "breakup", "heartbreak"):
            return 70.0
        if tag in ("romantic", "love songs", "slow jams", "valentine"):
            return 80.0
        return 90.0

    def _mood_to_features(self, mood: str, tag: str) -> tuple[float, float]:
        """Approximate valence/energy from mood (for compatibility with TrackRef)."""
        estimates = {
            "sad": (0.2, 0.35),
            "motivational": (0.7, 0.85),
            "romantic": (0.75, 0.5),
            "energetic": (0.8, 0.9),
        }
        return estimates.get(mood, (0.5, 0.5))
