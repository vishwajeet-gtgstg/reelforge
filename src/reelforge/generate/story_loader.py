"""Story loader: reads character + story templates from YAML data files.

Characters live in data/characters/<name>.yaml.
Story templates live in data/stories/<name>.yaml + data/stories/index.yaml (niche→template map).

Both are pure DATA — adding a character or story requires zero Python changes.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

_DATA_DIR = Path(__file__).resolve().parents[3] / "data"
_CHARACTERS_DIR = _DATA_DIR / "characters"
_STORIES_DIR = _DATA_DIR / "stories"


class CharacterDef:
    """A character definition loaded from YAML."""

    def __init__(self, data: dict):
        self.name: str = data.get("name", "")
        self.display_name: str = data.get("display_name", self.name.title())
        self.image_prompt: str = data.get("image_prompt", f"photorealistic {self.name} character")
        self.voice_id: str = data.get("voice_id", "")
        self.gender: str = data.get("gender", "male")
        self.traits: list[str] = data.get("traits", [])
        self.settings: list[str] = data.get("settings", [])

    def __repr__(self):
        return f"CharacterDef({self.name})"


class StoryTemplate:
    """A story arc template loaded from YAML."""

    def __init__(self, data: dict):
        self.name: str = data.get("name", "")
        self.display_name: str = data.get("display_name", self.name)
        self.niche: str = data.get(" niche", "")
        self.language: str = data.get("language", "hi")
        self.min_duration_s: float = data.get("min_duration_s", 20)
        self.max_duration_s: float = data.get("max_duration_s", 35)
        self.scenes: list[dict] = data.get("scenes", [])

    @property
    def total_duration_s(self) -> float:
        return sum(s.get("duration_s", 5) for s in self.scenes)

    def __repr__(self):
        return f"StoryTemplate({self.name}, {len(self.scenes)} scenes, {self.total_duration_s:.0f}s)"


def load_character(name: str) -> CharacterDef | None:
    """Load a character by name from data/characters/<name>.yaml."""
    path = _CHARACTERS_DIR / f"{name.lower()}.yaml"
    if not path.exists():
        return None
    return CharacterDef(yaml.safe_load(path.read_text()))


def load_story_template(name: str) -> StoryTemplate | None:
    """Load a story template by name from data/stories/<name>.yaml."""
    path = _STORIES_DIR / f"{name}.yaml"
    if not path.exists():
        return None
    return StoryTemplate(yaml.safe_load(path.read_text()))


def load_story_for_niche(niche: str) -> StoryTemplate:
    """Pick the best story template for a niche via data/stories/index.yaml."""
    index_path = _STORIES_DIR / "index.yaml"
    if index_path.exists():
        index = yaml.safe_load(index_path.read_text())
        # Try exact niche match, then default
        template_name = (index.get("by_niche", {}).get(niche.lower())
                         or index.get("by_niche", {}).get(niche.lower().split()[0])
                         or index.get("default", "office_first_day"))
    else:
        template_name = "office_first_day"
    template = load_story_template(template_name)
    return template or load_story_template("office_first_day")


def list_characters() -> list[str]:
    """List all available character names."""
    return sorted(p.stem for p in _CHARACTERS_DIR.glob("*.yaml"))


def list_stories() -> list[str]:
    """List all available story template names."""
    return sorted(p.stem for p in _STORIES_DIR.glob("*.yaml") if p.name != "index.yaml")
