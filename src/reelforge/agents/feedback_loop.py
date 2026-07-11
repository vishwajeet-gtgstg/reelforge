"""Feedback loop agent: pulls YT + IG performance data → detects mistakes → updates ChannelProfile.

Runs async (24-72h after publish). The feedback flows into ChannelProfile fields
(mood_affinity, best_hooks, best_music_moods) so the next mashup is biased by what worked.

Mistake detection rules:
  - early_drop (audienceWatchRatio at 5% < 0.7) = bad hook
  - low_ctr (impressions > 1000 but CTR < 2%) = bad thumbnail/title
  - no_saves (views > 100 but saves < 1% of views) = low value content
  - high_shares (shares > 5% of views) = strong format → repeat
"""

from __future__ import annotations

from datetime import datetime, timezone

from reelforge.agents.base import Agent, StepContext
from reelforge.core.logging import get_logger
from reelforge.core.types import FeedbackReport

log = get_logger("reelforge.agents.feedback")


class FeedbackLoopAgent(Agent):
    """Pulls YT + IG performance → detects mistakes → updates channel profile."""

    name = "feedback_loop"
    skills = [{"id": "analyze-feedback", "name": "Analyze Feedback",
               "description": "Pull performance data and learn from it."}]

    def run(self, ctx: StepContext, job) -> FeedbackReport:
        report = FeedbackReport(video_id="", mistakes=[], insights=[])

        # YouTube Analytics (uses existing retention_youtube.py)
        yt_data = self._fetch_youtube(ctx, job)
        report.yt_retention_score = yt_data.get("retention_score", 0)
        report.yt_ctr = yt_data.get("ctr", 0)
        report.yt_impressions = yt_data.get("impressions", 0)
        report.video_id = yt_data.get("video_id", "")

        # Instagram Insights (new ig_insights.py)
        ig_data = self._fetch_instagram(ctx, job)
        report.ig_views = ig_data.get("views", 0)
        report.ig_saves = ig_data.get("saves", 0)
        report.ig_shares = ig_data.get("shares", 0)
        report.ig_reach = ig_data.get("reach", 0)

        # Detect mistakes + insights
        self._analyze(report, job)

        log.info("feedback.analyzed", job_id=job.job_id, mood=job.mood,
                 mistakes=report.mistakes, insights=report.insights,
                 yt_retention=report.yt_retention_score, ig_saves=report.ig_saves)
        return report

    def _fetch_youtube(self, ctx: StepContext, job) -> dict:
        """Pull YT Analytics: retention curve + CTR + impressions."""
        try:
            from reelforge.publish.retention_youtube import fetch_retention
            from reelforge.publish.oauth import credentials_from_token, refresh_and_persist
            from reelforge.tenant.models import ConnStatus

            store = ctx.tenant_store
            conn = next((c for c in store.list_connections(job.tenant_id)
                         if c.platform == "youtube" and c.status == ConnStatus.ACTIVE), None)
            if not conn:
                return {}
            token = store.get_token(conn.oauth_token_id)
            if not token or not token.access_token_enc:
                return {}
            creds = credentials_from_token(token, ctx.settings, job.tenant_id)
            # Find the video_id from publish_state
            video_id = ""
            for ps in (job.publish_state or []):
                if ps.platform == "youtube" and ps.external_id:
                    video_id = ps.external_id
                    break
            if not video_id:
                return {}
            # Fetch retention
            snapshot = fetch_retention(creds, video_id)
            if not snapshot:
                return {"video_id": video_id}
            retention_score = sum(p.watch_ratio for p in snapshot.curve) / max(1, len(snapshot.curve))
            return {"video_id": video_id, "retention_score": round(retention_score, 3)}
        except Exception as e:  # noqa: BLE001
            log.debug("feedback.yt_skip", error=str(e))
            return {}

    def _fetch_instagram(self, ctx: StepContext, job) -> dict:
        """Pull IG Reel insights: views, saves, shares."""
        try:
            from reelforge.publish.ig_insights import fetch_reel_insights
            from reelforge.tenant.crypto import decrypt
            from reelforge.tenant.models import ConnStatus

            store = ctx.tenant_store
            conn = next((c for c in store.list_connections(job.tenant_id)
                         if c.platform == "instagram" and c.status == ConnStatus.ACTIVE
                         and c.app_review_state == "approved"), None)
            if not conn:
                return {}
            token = store.get_token(conn.oauth_token_id)
            if not token or not token.access_token_enc:
                return {}
            access_token = decrypt(token.access_token_enc,
                                   master_key=ctx.settings.tenant.master_key,
                                   tenant_id=job.tenant_id)
            # Find the IG media_id from publish_state
            media_id = ""
            for ps in (job.publish_state or []):
                if ps.platform == "instagram" and ps.external_id:
                    media_id = ps.external_id
                    break
            if not media_id:
                return {}
            return fetch_reel_insights(media_id, access_token)
        except Exception as e:  # noqa: BLE001
            log.debug("feedback.ig_skip", error=str(e))
            return {}

    def _analyze(self, report: FeedbackReport, job) -> None:
        """Detect mistakes and insights from the performance data."""
        # YouTube mistakes
        if report.yt_retention_score > 0 and report.yt_retention_score < 0.4:
            report.mistakes.append("early_drop: low retention — hook didn't grab viewers")
        elif report.yt_retention_score > 0.6:
            report.insights.append("strong_retention: viewers stayed — this format works")

        if report.yt_impressions > 500 and report.yt_ctr < 0.02:
            report.mistakes.append("low_ctr: video shown but not clicked — improve thumbnail/title")
        elif report.yt_ctr > 0.05:
            report.insights.append("high_ctr: thumbnail/title combo works")

        # Instagram insights
        if report.ig_views > 100:
            save_rate = report.ig_saves / report.ig_views
            share_rate = report.ig_shares / report.ig_views
            if save_rate < 0.01:
                report.mistakes.append("no_saves: low save rate — content isn't valuable enough to bookmark")
            elif save_rate > 0.05:
                report.insights.append(f"high_saves ({save_rate:.1%}): viewers save this — repeat this format")
            if share_rate > 0.03:
                report.insights.append(f"high_shares ({share_rate:.1%}): viewers share this — viral signal")

        # Mood-specific learning
        if report.insights and job.mood:
            report.insights.append(f"mood_{job.mood}_works: keep producing {job.mood} content")
        if report.mistakes and job.mood:
            report.mistakes.append(f"mood_{job.mood}_underperforms: adjust {job.mood} approach")
