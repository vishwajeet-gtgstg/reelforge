"""Mood loader: reads mood configs from data/moods/<name>.yaml.

Each mood defines: Spotify search keywords, audio-feature filters, TMDB genres/keywords,
color grading, and caption style. Adding a mood = 1 YAML file.
"""

from __future__ import annotations

from pathlib import Path

import yaml

_MOODS_DIR = Path(__file__).resolve().parents[3] / "data" / "moods"


class MoodConfig:
    """A mood definition loaded from YAML."""

    def __init__(self, data: dict):
        self.name: str = data.get("name", "")
        self.display_name: str = data.get("display_name", self.name.title())
        self.spotify_keywords: list[str] = data.get("spotify_keywords", [])
        self.audio_features: dict = data.get("audio_features", {})
        self.tmdb_genres: list[int] = data.get("tmdb_genres", [])
        self.tmdb_keywords: list[str] = data.get("tmdb_keywords", [])
        self.color_grade: dict = data.get("color_grade", {})
        self.caption_style: str = data.get("caption_style", "lyrics_overlay")
        self.caption_text_examples: list[str] = data.get("caption_text_examples", [])


def load_mood(mood: str) -> MoodConfig | None:
    """Load a mood by name from data/moods/<name>.yaml."""
    path = _MOODS_DIR / f"{mood.lower()}.yaml"
    if not path.exists():
        return None
    return MoodConfig(yaml.safe_load(path.read_text()))


def list_moods() -> list[str]:
    """List all available moods."""
    return sorted(p.stem for p in _MOODS_DIR.glob("*.yaml"))
