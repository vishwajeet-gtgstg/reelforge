"""Spotify music discovery provider — mood-filtered track discovery.

Spotify Web API (free, Client Credentials auth). Searches by mood keywords, then filters
by audio-features (valence = happiness, energy = intensity). Returns TrackRef list with
preview_url (30s MP3), BPM, valence, energy.

Config: SPOTIFY_CLIENT_ID + SPOTIFY_CLIENT_SECRET in .env (free from developer.spotify.com)
"""

from __future__ import annotations

import os
import base64

import httpx

from reelforge.core.errors import NonRetriableError
from reelforge.core.logging import get_logger
from reelforge.core.types import TrackRef
from reelforge.generate.mood_loader import load_mood

log = get_logger("reelforge.providers.music_spotify")

_TOKEN_URL = "https://accounts.spotify.com/api/token"
_API = "https://api.spotify.com/v1"


class SpotifyMusicProvider:
    """Spotify Web API → mood-filtered trending tracks."""

    def __init__(self) -> None:
        self._token: str | None = None

    def _get_token(self) -> str:
        if self._token:
            return self._token
        cid = os.environ.get("SPOTIFY_CLIENT_ID", "")
        secret = os.environ.get("SPOTIFY_CLIENT_SECRET", "")
        if not cid or not secret:
            raise NonRetriableError("SPOTIFY_CLIENT_ID/SECRET not set")
        creds = base64.b64encode(f"{cid}:{secret}".encode()).decode()
        r = httpx.post(_TOKEN_URL, data={"grant_type": "client_credentials"},
                        headers={"Authorization": f"Basic {creds}"}, timeout=15)
        if r.status_code >= 400:
            raise NonRetriableError(f"Spotify auth failed: {r.status_code} {r.text[:200]}")
        self._token = r.json()["access_token"]
        return self._token

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self._get_token()}"}

    def discover(self, mood: str, limit: int = 10) -> list[TrackRef]:
        """Discover tracks matching a mood. Returns sorted by mood-fit score."""
        mood_config = load_mood(mood)
        if not mood_config:
            raise NonRetriableError(f"Unknown mood: {mood}")

        keywords = mood_config.spotify_keywords or [f"{mood} songs"]
        all_tracks: list[TrackRef] = []

        for kw in keywords[:2]:  # search top 2 keywords
            r = httpx.get(f"{_API}/search",
                          params={"q": kw, "type": "track", "limit": min(limit, 10)},
                          headers=self._headers(), timeout=20)
            if r.status_code == 429:
                retry = int(r.headers.get("Retry-After", 5))
                log.warning("spotify.rate_limited", retry_after=retry)
                continue
            if r.status_code >= 400:
                log.warning("spotify.search_error", status=r.status_code, text=r.text[:200])
                continue
            items = r.json().get("tracks", {}).get("items", [])
            track_ids = [it["id"] for it in items if it.get("id")]
            if not track_ids:
                continue

            # Batch audio-features lookup
            feats_r = httpx.get(f"{_API}/audio-features",
                                params={"ids": ",".join(track_ids)},
                                headers=self._headers(), timeout=15)
            if feats_r.status_code >= 400:
                continue
            feats = {f["id"]: f for f in feats_r.json().get("audio_features", []) if f}

            for item in items:
                tid = item.get("id")
                feat = feats.get(tid)
                if not feat:
                    continue
                # Filter by mood audio-features
                af = mood_config.audio_features
                v, e = feat.get("valence", 0.5), feat.get("energy", 0.5)
                if af.get("valence_max") is not None and v > af["valence_max"]:
                    continue
                if af.get("valence_min") is not None and v < af["valence_min"]:
                    continue
                if af.get("energy_max") is not None and e > af["energy_max"]:
                    continue
                if af.get("energy_min") is not None and e < af["energy_min"]:
                    continue

                artists = ", ".join(a["name"] for a in item.get("artists", []))
                all_tracks.append(TrackRef(
                    name=item.get("name", ""),
                    artist=artists,
                    spotify_uri=item.get("uri", ""),
                    preview_url=item.get("preview_url") or "",
                    bpm=feat.get("tempo", 0),
                    valence=v, energy=e, mood=mood,
                ))

        # Deduplicate by name+artist, sort by mood fit (distance from ideal valence/energy)
        seen = set()
        unique = []
        for t in all_tracks:
            key = (t.name, t.artist)
            if key not in seen:
                seen.add(key)
                unique.append(t)

        af = mood_config.audio_features
        ideal_v = (af.get("valence_min", 0) + af.get("valence_max", 1)) / 2
        ideal_e = (af.get("energy_min", 0) + af.get("energy_max", 1)) / 2
        unique.sort(key=lambda t: abs(t.valence - ideal_v) + abs(t.energy - ideal_e))

        log.info("spotify.discover", mood=mood, found=len(unique),
                 keywords=keywords[:2], top=unique[0].name if unique else "(none)")
        return unique[:limit]
