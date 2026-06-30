"""LLM copywriting for publish metadata (title + hashtags), with heuristic fallback.

One structured call per reel. If no LLM is reachable (Ollama not running / no API key),
returns None and the caller falls back to the clip's hook text + default tags — the
pipeline never breaks for want of an LLM.
"""

from __future__ import annotations

import re

_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "hashtags": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["title", "hashtags"],
}

_DEFAULT_TAGS = ["reels", "viral", "shorts", "fyp"]


def _clean_tag(t: str) -> str:
    return re.sub(r"[^a-z0-9_]", "", str(t).lower().lstrip("#"))[:40]


def generate_copy(llm, *, body: str, hook: str, max_hashtags: int = 8) -> tuple[str, list[str]] | None:
    """Return (title, hashtags) from the LLM, or None if unavailable/parse-failed."""
    try:
        d = llm.complete_json(
            "You write short-form video metadata. Return ONLY JSON.",
            f"Write a punchy, curiosity-driven title (<=70 chars) and {max_hashtags} relevant, "
            f"discoverable hashtags for a short video.\nHook: {hook[:160]}\nBody: {body[:400]}\n"
            f'JSON: {{"title": "...", "hashtags": ["...", "..."]}}',
            json_schema=_SCHEMA,
        )
    except Exception:  # noqa: BLE001  (no LLM / bad JSON -> heuristic)
        return None

    title = str(d.get("title", "")).strip().strip('"')[:100]
    tags = [_clean_tag(t) for t in d.get("hashtags", []) if _clean_tag(t)]
    if not title or len(tags) < 2:
        return None
    return title, tags[:max_hashtags]


def fallback_copy(hook: str, body: str) -> tuple[str, list[str]]:
    """Heuristic copy used when the LLM is unavailable."""
    title = (hook or body or "Reel")[:100]
    return title, _DEFAULT_TAGS
