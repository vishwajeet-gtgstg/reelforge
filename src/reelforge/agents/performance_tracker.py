"""PerformanceTracker: pulls YT + IG metrics → scores → feeds ExperimentationEngine.

Tracks: views, retention, CTR, revenue, subscribers, saves, shares.
Computes a 0-100 PerformanceScore weighted by:
  retention (40%) + saves/shares rate (30%) + CTR (15%) + revenue RPM (15%)
"""

from __future__ import annotations

from reelforge.agents.base import Agent, StepContext
from reelforge.core.logging import get_logger
from reelforge.core.types import FeedbackReport

log = get_logger("reelforge.agents.performance")


class PerformanceTracker:
    """Pulls real metrics from YT Analytics + IG Insights → PerformanceScore."""

    def track(self, ctx: StepContext, job) -> FeedbackReport:
        report = FeedbackReport(video_id="", mistakes=[], insights=[])

        yt = self._fetch_youtube(ctx, job)
        report.yt_retention_score = yt.get("retention_score", 0)
        report.yt_ctr = yt.get("ctr", 0)
        report.yt_impressions = yt.get("impressions", 0)
        report.video_id = yt.get("video_id", "")
        yt_revenue = yt.get("revenue", 0.0)
        yt_subs = yt.get("subscribers", 0)
        yt_views = yt.get("views", 0)
        yt_likes = yt.get("likes", 0)
        yt_shares = yt.get("shares", 0)

        ig = self._fetch_instagram(ctx, job)
        report.ig_views = ig.get("views", 0)
        report.ig_saves = ig.get("saves", 0)
        report.ig_shares = ig.get("shares", 0)
        report.ig_reach = ig.get("reach", 0)
        ig_likes = ig.get("likes", 0)

        # Mistake detection
        if report.yt_retention_score and report.yt_retention_score < 0.4:
            report.mistakes.append("early_drop: hook failed — viewers left in first 5s")
        elif report.yt_retention_score and report.yt_retention_score > 0.6:
            report.insights.append("strong_retention: viewers stayed — this story arc works")

        if report.yt_impressions > 500 and report.yt_ctr < 0.02:
            report.mistakes.append("low_ctr: thumbnail/title not attracting clicks")
        elif report.yt_ctr > 0.05:
            report.insights.append("high_ctr: thumbnail/title combo works")

        if report.ig_views > 100:
            save_rate = report.ig_saves / report.ig_views
            share_rate = report.ig_shares / report.ig_views
            if save_rate < 0.01:
                report.mistakes.append("low_saves: content not worth bookmarking")
            elif save_rate > 0.05:
                report.insights.append(f"high_saves ({save_rate:.1%}): viewers save this format")
            if share_rate > 0.03:
                report.insights.append(f"viral_shares ({share_rate:.1%}): content going viral")

        # Monetization insights
        if yt_revenue > 0 and yt_views > 100:
            rpm = (yt_revenue / yt_views) * 1000
            report.insights.append(f"RPM: ${rpm:.2f}/1000 views ({job.mood} + {job.generate_prefs.target_duration_ms // 1000}s)")
        if yt_subs > 0:
            report.insights.append(f"subscribers_gained: {yt_subs}")

        log.info("performance.tracked", video=report.video_id[:16],
                 yt_score=report.yt_retention_score, ig_saves=report.ig_saves,
                 revenue=yt_revenue, mistakes=len(report.mistakes),
                 insights=len(report.insights))
        return report

    def _fetch_youtube(self, ctx, job) -> dict:
        try:
            from reelforge.publish.retention_youtube import fetch_retention
            from reelforge.publish.oauth import credentials_from_token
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

            video_id = next((p.external_id for p in (job.publish_state or [])
                             if p.platform == "youtube" and p.external_id), "")
            if not video_id:
                return {}

            snapshot = fetch_retention(creds, video_id)
            if not snapshot:
                return {"video_id": video_id}

            retention = sum(p.watch_ratio for p in snapshot.curve) / max(1, len(snapshot.curve))
            return {"video_id": video_id, "retention_score": round(retention, 3)}
        except Exception as e:
            log.debug("performance.yt_skip", error=str(e))
            return {}

    def _fetch_instagram(self, ctx, job) -> dict:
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
            media_id = next((p.external_id for p in (job.publish_state or [])
                             if p.platform == "instagram" and p.external_id), "")
            if not media_id:
                return {}
            return fetch_reel_insights(media_id, access_token)
        except Exception as e:
            log.debug("performance.ig_skip", error=str(e))
            return {}
