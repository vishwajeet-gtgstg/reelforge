"""VOD SEO — auto-chapter the stream VOD description from live markers + clips.

YouTube auto-parses chapters when the description has >=3 lines "mm:ss Title"
and the first one is 00:00. Chapters boost watch-time (jumpable VODs retain).
"""

from __future__ import annotations

from pathlib import Path

from reelforge.core.logging import get_logger

log = get_logger("reelforge.stream.vod_seo")


def _service():
    from reelforge.stream.live_watch import _service as build

    return build()


def _fmt(ms: int) -> str:
    s = max(0, int(ms // 1000))
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{h:d}:{m:02d}:{sec:02d}" if h else f"{m:02d}:{sec:02d}"


def update_vod_seo(video_id: str, *, title: str | None = None,
                   chapters: list[tuple[int, str]] | None = None,
                   extra_description: str = "") -> bool:
    """chapters: [(offset_ms, label)] — first forced to 00:00 Start; >=3 kept."""
    svc, _ = _service()
    v = svc.videos().list(part="snippet", id=video_id).execute()
    items = v.get("items") or []
    if not items:
        log.warning("vod_seo.video_not_found", video=video_id)
        return False
    snip = items[0]["snippet"]
    desc = snip.get("description", "")

    lines = []
    if chapters:
        chs = sorted(chapters)
        merged = [(0, "Start")] + [(ms, label) for ms, label in chs if ms >= 30_000]
        # dedupe near-identical offsets (<15s apart keep first)
        seen: list[int] = []
        kept = []
        for ms, label in merged:
            if all(ms - s >= 15_000 for s in seen):
                kept.append((ms, label))
                seen.append(ms)
        if len(kept) >= 3:
            lines += ["", "⏱ CHAPTERS"] + [f"{_fmt(ms)} {label[:70]}" for ms, label in kept]

    new_desc = (desc + "\n" + extra_description).strip() + ("\n".join(lines) if lines else "")
    body = {"id": video_id, "snippet": {
        "categoryId": snip.get("categoryId", "20"),
        "description": new_desc[:4800],
        "title": (title or snip.get("title", ""))[:95],
    }}
    svc.videos().update(part="snippet", body=body).execute()
    log.info("vod_seo.updated", video=video_id, title=title or "(unchanged)",
             chapters=len(lines) - 2 if lines else 0)
    return True
