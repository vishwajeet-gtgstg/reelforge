"""Trend research agent: aggregate real trend sources for a niche.

G4: GDELT (free, no key) is the primary real source — always called. Reddit (PRAW) and
YouTube (mostPopular) are gated (creds); each is tried independently and skipped on failure.
Audio is curated (Meta/IG trending audio has no API; TikTok is academic-only -> never
runtime-scraped). If every real source comes back empty (offline), falls back to curated
hooks so the pipeline still produces a script.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from reelforge.agents.base import Agent, StepContext
from reelforge.core.types import TrendReport, TrendSignal

# Curated per-niche fallback (formats + audio; hooks used only if no real signals).
_CURATED = {
    "finance": (
        ["The 1 money rule the rich use that schools don't teach",
         "Why this index fund quietly beats 90% of advisors"],
        ["split-screen stat reveal", "fast-cut money tips"],
        ["lofi chill", "motivational beat"],
    ),
}
_DEFAULT = (
    ["This one habit changed how I work forever", "Nobody talks about this creator growth secret"],
    ["talking-head + b-roll cuts", "text-on-screen hook"],
    ["lofi chill", "upbeat pop"],
)

_CURATED_AUDIO_PATH = Path(__file__).resolve().parents[3] / "data" / "curated_audio.json"


def _load_curated_audio(niche: str) -> list[str]:
    """Load trending audio suggestions from data/curated_audio.json (curated; no API)."""
    try:
        data = json.loads(_CURATED_AUDIO_PATH.read_text())
        entry = data.get("niches", {}).get(niche.lower(), data.get("niches", {}).get("_default", {}))
        return entry.get("trending", ["lofi chill", "upbeat pop"])
    except Exception:  # noqa: BLE001  (file missing/parse -> fallback)
        return ["lofi chill", "upbeat pop"]


def _dedup(signals: list[TrendSignal]) -> list[TrendSignal]:
    seen, out = set(), []
    for s in signals:
        key = s.text.lower().strip()[:80]
        if key and key not in seen:
            seen.add(key)
            out.append(s)
    return out


class TrendResearchAgent(Agent):
    """Find trending topics/formats/audio for a niche to seed generated scripts."""

    name = "trend_research"
    skills = [{"id": "research-trends", "name": "Research Trends",
               "description": "Aggregate real trend sources (GDELT/Reddit/YouTube) for a niche."}]

    def run(self, ctx: StepContext, niche: str, channel_id: str = "") -> TrendReport:
        from reelforge.agents.trend import gdelt, reddit, youtube
        from reelforge.core.logging import get_logger

        log = get_logger("reelforge.agents.trend")
        now = datetime.now(timezone.utc)
        sources_used: list[str] = []
        topics: list[TrendSignal] = []
        # GDELT is free + keyless — always try. Reddit/YouTube are gated (return [] without creds).
        for name, mod in (("gdelt", gdelt), ("reddit", reddit), ("youtube", youtube)):
            try:
                got = mod.fetch(niche, limit=6)
                if got:
                    topics.extend(got)
                    sources_used.append(name)
            except Exception as e:  # noqa: BLE001  (source down / parse error -> skip)
                log.debug("trend.source_failed", source=name, error=str(e))

        topics = _dedup(topics)
        topics.sort(key=lambda t: t.score, reverse=True)

        hooks, formats, _audio = _CURATED.get(niche.lower(), _DEFAULT)
        audio = _load_curated_audio(niche)  # G6: curated per-niche audio suggestions (JSON)
        if topics:
            rising_hooks = [t.text for t in topics[:3]]
        else:
            rising_hooks = hooks  # offline fallback so the script step still runs

        report = TrendReport(
            niche=niche, rising_hooks=rising_hooks, trending_topics=topics,
            trending_formats=formats,
            breaking_news=[t for t in topics if t.source == "gdelt"][:3],
            suggested_audio_names=audio, fetched_at=now,
        )
        log.info("trend.research_done", niche=niche, signals=len(topics),
                 sources=sources_used or ["(curated fallback)"])
        return report
