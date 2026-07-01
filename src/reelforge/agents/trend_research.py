"""Trend research agent: discover what's trending for a niche (topics/formats/hooks/audio).

G0 returns a curated/canned TrendReport so the generate pipeline runs end-to-end. Real
free sources (Reddit PRAW, YouTube mostPopular, GDELT, pytrends) land in G4. Audio is
NEVER runtime-scraped — Meta/IG trending audio has no API and TikTok is academic-only, so
``suggested_audio_names`` is curated.
"""

from __future__ import annotations

from datetime import datetime, timezone

from reelforge.agents.base import Agent, StepContext
from reelforge.core.types import TrendReport, TrendSignal

# Curated per-niche fallback (G0). G4 replaces with live sources.
_CURATED = {
    "finance": (
        ["The 1 money rule the rich use that schools don't teach",
         "Why this index fund quietly beats 90% of advisors",
         "I tracked every rupee for 30 days — the result shocked me"],
        ["split-screen stat reveal", "fast-cut money tips", "POV: first paycheck"],
        ["lofi chill", "motivational beat", "trending synth"],
    ),
}
_DEFAULT = (
    ["This one habit changed how I work forever",
     "Nobody talks about this — but it's why creators blow up",
     "I tried the viral method for a week, here's the truth"],
    ["talking-head + b-roll cuts", "text-on-screen hook", "before/after reveal"],
    ["lofi chill", "upbeat pop", "cinematic ambient"],
)


class TrendResearchAgent(Agent):
    """Find trending topics/formats/audio for a niche to seed generated scripts."""

    name = "trend_research"
    skills = [{"id": "research-trends", "name": "Research Trends",
               "description": "Discover trending topics/formats/audio for a niche."}]

    def run(self, ctx: StepContext, niche: str, channel_id: str = "") -> TrendReport:
        hooks, formats, audio = _CURATED.get(niche.lower(), _DEFAULT)
        now = datetime.now(timezone.utc)
        topics = [TrendSignal(text=h, source="curated", score=round(0.9 - i * 0.1, 2),
                              fetched_at=now) for i, h in enumerate(hooks)]
        report = TrendReport(
            niche=niche, rising_hooks=hooks, trending_topics=topics,
            trending_formats=formats, breaking_news=[],
            suggested_audio_names=audio, fetched_at=now,
        )
        from reelforge.core.logging import get_logger
        get_logger("reelforge.agents.trend").info(
            "trend.research_done", niche=niche, hooks=len(hooks), sources="(curated; G4=live)")
        return report
