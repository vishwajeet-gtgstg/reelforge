"""Description/caption templating (Jinja2), per-platform, tenant-overridable.

YouTube: clickable links work; chapters auto-parse from description timestamps
(>=3 lines, first at 00:00). Instagram: NO clickable caption links -> link-in-bio.
Front-load the hook into the first 125 chars (the IG fold).
"""

from __future__ import annotations

from jinja2 import Environment, BaseLoader

from reelforge.core.types import ReelManifest, Snippet

_env = Environment(loader=BaseLoader(), autoescape=False, trim_blocks=True, lstrip_blocks=True)

_YT_TEMPLATE = _env.from_string(
    """{{ title }}

{{ hook }}

{{ body }}

{% if chapters %}⏱️ Chapters
{% for c in chapters %}{{ c.ts }} {{ c.label }}
{% endfor %}
{% endif %}{% if tags %}{{ tags }}
{% endif %}{% if links %}🔗 Links
{% for l in links %}{{ l }}
{% endfor %}{% endif %}"""
)

_IG_TEMPLATE = _env.from_string(
    """{{ hook }}

{{ body }}

{% if hashtags %}{{ hashtags }}
{% endif %}{% if bio_link %}🔗 {{ bio_link }} (link in bio){% endif %}"""
)


def build_description(
    *, snippet: Snippet, hook: str = "", body: str = "",
    chapters: list[dict] | None = None, links: list[str] | None = None,
) -> str:
    chapters = chapters or []
    if chapters and chapters[0]["ts"] != "00:00":
        # YT ignores chapters unless the first timestamp is 00:00.
        chapters = [{"ts": "00:00", "label": "Intro"}, *chapters]
    desc = _YT_TEMPLATE.render(
        title=snippet.title, hook=hook, body=body or snippet.description,
        chapters=chapters, tags=" ".join(f"#{t.lstrip('#')}" for t in snippet.tags),
        links=links or [],
    )
    return desc[:5000]


def build_caption(
    *, snippet: Snippet, hook: str = "", body: str = "",
    bio_link: str = "",
) -> str:
    cap = _IG_TEMPLATE.render(
        hook=hook or snippet.title, body=body or snippet.description,
        hashtags=" ".join(f"#{t.lstrip('#')}" for t in snippet.tags), bio_link=bio_link,
    )
    return cap[:2200]


def chapters_from_manifest(manifest: ReelManifest) -> list[dict]:
    """Derive YT chapter timestamps from hook/body/cta ranges."""
    out: list[dict] = []
    if manifest.hook:
        out.append({"ts": _ms_to_ts(manifest.hook.get("ms_range", [0, 0])[0]), "label": "Hook"})
    if manifest.cta:
        out.append({"ts": _ms_to_ts(manifest.cta.get("ms_range", [0, 0])[0]), "label": "CTA"})
    return out


def _ms_to_ts(ms: int) -> str:
    s = max(0, ms // 1000)
    return f"{s // 60:02d}:{s % 60:02d}"
