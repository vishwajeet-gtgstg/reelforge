"""AutomationLoop: the autonomous daily content engine.

One cycle = pick a fresh (pipeline, combo) → run ONE generate/mood-mashup job that
auto-publishes to BOTH YouTube + Instagram → record the trend → update ramp state.

Safety-first by design (the user's Meta business was once flagged for "automation"):
  - kill-switches: ``automation.enabled`` config + a persisted ``paused`` flag (auto-set
    after ``pause_after_failures`` consecutive failures, or immediately on a restriction-
    signal error like "not allowed to advertise" / signupRequired / auth errors).
  - cadence: respects ``current_cadence`` (starts at ``start_cadence_per_day``, ramps
    toward ``target_cadence_per_day`` after ``ramp_clean_days_required`` clean days).
  - spacing: skips if the last post was within ``min_gap_minutes``; adds ``jitter_minutes``
    of random delay before the heavy work (human-like).
  - variety: rotates pipelines (alternate mashup/generate) and moods/niches; the per-day
    trend_key dedup means each combo ships at most once per day.

CLI entrypoint: ``reelforge agent run`` (one cycle). The launchd schedule (``reelforge
agent install-cron``) triggers several cycles per day at spread times; each cycle posts at
most one reel, bounded by the cadence cap, so cranking up the launchd frequency alone can
never exceed ``target_cadence_per_day``.
"""

from __future__ import annotations

import os
import random
import socket
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from reelforge.core.config import Settings, load_config
from reelforge.core.logging import get_logger

log = get_logger("reelforge.control.automation")

_MOODS = ["sad", "motivational", "romantic", "energetic"]
_NICHES = ["entertainment", "bollywood", "motivation"]
_PLATFORMS = ["youtube", "instagram"]
# Error fragments that smell like a platform restriction → pause immediately.
_RESTRICTION_SIGNALS = [
    "not allowed to advertise", "signuprequired", "business account not allowed",
    "is restricted", "permission denied", "insufficient permission", "(403)",
    "invalid credential", "access token", "instagram api error",
]


class AutomationLoop:
    """Runs one autonomous publish cycle. Stateless across cycles except for persisted state."""

    def __init__(self, settings: Settings | None = None, orchestrator=None) -> None:
        self.settings = settings or load_config()
        from reelforge.control.orchestrator import Orchestrator

        self.orch = orchestrator or Orchestrator(self.settings)
        self.ts = self.orch.tenant_store
        self.cfg = self.settings.automation
        self._tunnel_url: str | None = None

    # ------------------------------------------------------------------ #
    def run_cycle(self, force: bool = False) -> dict:
        """One cycle. Returns a summary dict (action ∈ published/skipped/failed)."""
        from reelforge.tenant.bootstrap import bootstrap_self_account

        bootstrap_self_account(self.ts)
        # Welcome + process any new operator feedback before this cycle posts.
        try:
            from reelforge.control.feedback import FeedbackIntake
            fb = FeedbackIntake(tenant_store=self.ts, settings=self.settings).process()
            if fb["processed"]:
                log.info("automation.feedback_processed", **fb)
        except Exception as e:  # noqa: BLE001
            log.warning("automation.feedback_error", error=str(e))
        res: dict = {"action": "skipped", "reason": None, "job_id": None, "platforms": []}
        state = self._load_state()

        if not self.cfg.enabled and not force:
            res["reason"] = "automation.enabled=false (kill-switch)"; return res
        if state.get("paused") and not force:
            res["reason"] = f"paused: {state.get('paused_reason') or 'manual'}"; return res

        # Cadence cap. Some publish paths don't write the posts ledger, so also count the
        # trends this loop has recorded today (it always writes those on success).
        posted = max(self.ts.count_posts_today("self", "youtube"),
                     self.ts.count_posts_today("self", "instagram"),
                     self.ts.posted_today("self"))
        cadence = state.get("current_cadence") or self.cfg.start_cadence_per_day
        if posted >= cadence and not force:
            res["reason"] = f"cadence cap reached ({posted}/{cadence})"; return res

        # Human-like spacing: skip if the last post was too recent.
        if not force:
            last = self.ts.last_post_at("self", "youtube") or self.ts.last_post_at("self", "instagram")
            if last and (datetime.now(timezone.utc) - _parse(last)) < timedelta(minutes=self.cfg.min_gap_minutes):
                res["reason"] = f"min gap {self.cfg.min_gap_minutes}m since last post"; return res

        # IG needs a public video URL — bring up the tunnel (live cycles only).
        if not self.settings.safety.dry_run:
            try:
                self._ensure_tunnel()
            except Exception as e:  # noqa: BLE001
                self._record_failure(state, f"tunnel: {e}", restrict=False)
                self._save_state(state)
                res["action"] = "failed"; res["reason"] = f"tunnel: {e}"; return res

        combo = self._next_combo(state)
        if combo is None:
            res["reason"] = "no fresh combo today (all already posted)"; self._save_state(state); return res
        pipeline, combo_value, trend_key = combo

        if not self.settings.safety.dry_run and not force:
            self._jitter_sleep()  # human-like delay; --force (manual/validation) skips it

        try:
            job = self._run_job(pipeline, combo_value)
            published = [p.platform for p in job.publish_state
                         if p.status in ("published", "scheduled", "dryrun")]
            if not published:
                raise RuntimeError(f"job produced no publish state (state={job.state.value})")
            self._record_success(state, trend_key, pipeline, combo_value, job.job_id)
            res.update(action="published", job_id=job.job_id, platforms=published)
            log.info("automation.published", job_id=job.job_id, platforms=published,
                     pipeline=pipeline, combo=combo_value)
        except Exception as e:  # noqa: BLE001
            restrict = self._is_restriction(str(e))
            self._record_failure(state, str(e), restrict=restrict)
            res["action"] = "failed"; res["reason"] = str(e)[:240]
            log.error("automation.cycle_failed", error=str(e)[:240], restrict=restrict)

        self._save_state(state)
        return res

    # ------------------------------------------------------------------ #
    # Seams (overridable in tests) --------------------------------------- #
    def _run_job(self, pipeline: str, combo: str):
        """Create + process one job. Overridable seam for tests."""
        if pipeline == "recap":
            return self._run_recap(combo)
        from reelforge.control.orchestrator import CreateGenerateJobRequest, CreateMoodMashupRequest
        from reelforge.core.ids import new_id

        channel = self._channel_id()
        key = f"auto:{pipeline}:{combo}:{new_id('k')}"
        if pipeline == "mashup":
            req = CreateMoodMashupRequest(mood=combo, duration_ms=30_000, channel_id=channel,
                                          target_platforms=_PLATFORMS, auto_publish=True,
                                          idempotency_key=key)
            job = self.orch.create_mood_mashup_job(req)
        else:
            req = CreateGenerateJobRequest(niche=combo, duration_ms=45_000, channel_id=channel,
                                           target_platforms=_PLATFORMS, auto_publish=True,
                                           idempotency_key=key)
            job = self.orch.create_generate_job(req)
            # Pivot to original Seedance-scene reels (no avatar). Revert via env.
            job.generate_prefs.scene_visual = os.environ.get(
                "REELFORGE__AUTOMATION__SCENE_VISUAL", "video_gen")
            # Brain: pull the hottest trending topic (YouTube/GDELT/curated) and
            # seed the script with it — the orchestrator's TrendResearch runs on it.
            try:
                from reelforge.agents.content_discovery import ContentDiscoveryAgent

                ideas = ContentDiscoveryAgent().discover(None, niche=combo, limit=5)
                if ideas:
                    job.generate_prefs.trend_topic = ideas[0].content_query
                    log.info("automation.trend_picked", niche=combo,
                             topic=ideas[0].content_query[:60], source=ideas[0].source_type)
            except Exception as e:  # noqa: BLE001
                log.warning("automation.trend_discover_failed", error=str(e)[:120])
        return self.orch.process(job)

    def _run_recap(self, combo: str):
        """Movie-recap pipeline: pick a movie → ASR → LLM story analysis → TTS narration → HD reel → publish."""
        from types import SimpleNamespace

        from reelforge.agents.base import StepContext
        from reelforge.core.ids import new_id
        from reelforge.core.types import AssetRef, PublishRequest, Snippet
        from reelforge.data.store import get_asset_store
        from reelforge.generate.movie_analyzer import MovieAnalyzer
        from reelforge.generate.movie_recap_assembler import MovieRecapAssembler
        from reelforge.generate.mood_loader import load_mood
        from reelforge.publish.instagram import InstagramPublisher
        from reelforge.publish.youtube import YouTubePublisher
        from reelforge.providers.base import Capability
        from reelforge.providers.registry import get_registry

        movie_path = self._pick_movie()
        if not movie_path:
            raise RuntimeError("no fresh movie in data/source_videos/ to recap")

        ctx = StepContext(
            registry=get_registry(self.settings, tenant_id="self"),
            assets=get_asset_store(), settings=self.settings, tenant_id="self",
            job_id=f"recap_{new_id('k')}", tenant_store=self.ts,
        )
        movie_ref = ctx.assets.put(movie_path, tenant_id="self", kind="video",
                                   mime="video/mp4", original_name=os.path.basename(movie_path))
        movie_local = str(ctx.assets.get_local(movie_ref.asset_id, "self"))
        asr = ctx.registry.get(Capability.ASR)
        transcript = asr.transcribe(movie_ref, lang_hint="hi")
        analysis = MovieAnalyzer().analyze(ctx, transcript, mood=combo, target_duration_s=30.0)
        reel_ref, manifest = MovieRecapAssembler().assemble(
            ctx, movie_local, analysis, load_mood(combo))

        # Publish to both platforms
        hook = analysis.get("hook", "")[:80]
        states = []
        for plat in ("youtube", "instagram"):
            rr = AssetRef(
                asset_id=reel_ref.asset_id, tenant_id="self", kind="reel", mime="video/mp4",
                width=1080, height=1920, duration_ms=manifest.duration_ms,
                uri=(ctx.assets.signed_url(reel_ref.asset_id, tenant_id="self", public=True)
                     if plat == "instagram" else f"asset://{reel_ref.asset_id}"),
            )
            post = PublishRequest(reel_ref=rr, snippet=Snippet(title=hook, tags=["recap", combo]),
                                  platform=plat, privacy="public", hook=hook)
            try:
                result = (YouTubePublisher() if plat == "youtube"
                          else InstagramPublisher()).publish(post, tenant_id="self")
                states.append(SimpleNamespace(platform=plat, status=result.status))
            except Exception as e:  # noqa: BLE001
                states.append(SimpleNamespace(platform=plat, status="failed"))
                log.warning("recap.publish_failed", platform=plat, error=str(e)[:200])

        return SimpleNamespace(job_id=ctx.job_id, state=SimpleNamespace(value="completed"),
                               publish_state=states)

    def _pick_movie(self) -> str | None:
        """Pick a movie from data/source_videos/ not recapped in the last 30 days."""
        import glob

        since = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
        d = str(self.settings.paths.data_dir / "source_videos")
        for m in sorted(glob.glob(os.path.join(d, "*.mp4"))):
            key = f"recap:{os.path.basename(m)}"
            if not self.ts.is_trend_posted("self", key, since_iso=since):
                return m
        return None

    def _jitter_sleep(self) -> None:
        """Random human-like delay before the heavy work. Overridable seam."""
        time.sleep(random.uniform(0, self.cfg.jitter_minutes * 60))

    # ------------------------------------------------------------------ #
    def _next_combo(self, state: dict) -> tuple[str, str, str] | None:
        """Pick a fresh (pipeline, combo, trend_key) not posted in the last 24h."""
        mix = self.cfg.content_mix or "alternate"
        idx = int(state.get("combo_index") or 0)
        since = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
        today = datetime.now(timezone.utc).date().isoformat()
        tried = 0
        while tried < 8:
            pipeline = self._pipeline_for(mix, state)
            options = _MOODS if pipeline == "mashup" else _NICHES
            combo = options[idx % len(options)]
            trend_key = f"{pipeline}:{combo}:{today}"
            if not self.ts.is_trend_posted("self", trend_key, since_iso=since):
                state["combo_index"] = idx + 1
                state["next_pipeline"] = {"mashup": "generate", "generate": "recap",
                                          "recap": "mashup"}.get(pipeline, "mashup")
                return pipeline, combo, trend_key
            idx += 1; tried += 1
        return None

    def _pipeline_for(self, mix: str, state: dict) -> str:
        if mix in ("mashup", "generate", "recap"):
            return mix
        return state.get("next_pipeline") or "mashup"  # alternate

    def _channel_id(self) -> str:
        chs = [c for c in self.ts.list_channels("self") if c.platform == "youtube"]
        return chs[0].channel_id if chs else ""

    # ------------------------------------------------------------------ #
    def _record_success(self, state: dict, trend_key: str, pipeline: str,
                        combo: str, job_id: str) -> None:
        self.ts.record_posted_trend(tenant_id="self", trend_key=trend_key, pipeline=pipeline,
                                    combo=combo, job_id=job_id)
        state["consecutive_failures"] = 0
        state["paused"] = 0; state["paused_reason"] = None
        # Ramp: +1 clean day when the success crosses a UTC-day boundary.
        last = state.get("last_success_at")
        now = datetime.now(timezone.utc)
        if last and _parse(last).date() != now.date():
            state["clean_days"] = int(state.get("clean_days") or 0) + 1
        cur = int(state.get("current_cadence") or self.cfg.start_cadence_per_day)
        if int(state.get("clean_days") or 0) >= self.cfg.ramp_clean_days_required and cur < self.cfg.target_cadence_per_day:
            state["current_cadence"] = min(self.cfg.target_cadence_per_day, cur + self.cfg.cadence_increment)
            state["clean_days"] = 0
            log.info("automation.ramp_up", new_cadence=state["current_cadence"])
        state["last_success_at"] = now.isoformat()
        state["last_cycle_at"] = now.isoformat()

    def _record_failure(self, state: dict, reason: str, restrict: bool) -> None:
        state["clean_days"] = 0
        state["last_cycle_at"] = datetime.now(timezone.utc).isoformat()
        fails = int(state.get("consecutive_failures") or 0) + 1
        state["consecutive_failures"] = fails
        if restrict:
            state["paused"] = 1; state["paused_reason"] = f"restriction signal: {reason[:120]}"
            log.warning("automation.paused", reason=reason[:160])
            return
        if fails >= self.cfg.pause_after_failures:
            state["paused"] = 1; state["paused_reason"] = f"{fails} consecutive failures"
            log.warning("automation.paused", consecutive_failures=fails)

    def _is_restriction(self, msg: str) -> bool:
        m = (msg or "").lower()
        return any(s in m for s in _RESTRICTION_SIGNALS)

    # ------------------------------------------------------------------ #
    def _load_state(self) -> dict:
        s = self.ts.get_automation_state("self")
        s.setdefault("current_cadence", self.cfg.start_cadence_per_day)
        s.setdefault("clean_days", 0)
        s.setdefault("consecutive_failures", 0)
        s.setdefault("paused", 0)
        s.setdefault("paused_reason", None)
        s.setdefault("next_pipeline", "mashup")
        s.setdefault("combo_index", 0)
        return s

    def _save_state(self, state: dict) -> None:
        keep = {k: state[k] for k in (
            "current_cadence", "clean_days", "consecutive_failures", "paused",
            "paused_reason", "last_cycle_at", "last_success_at", "next_pipeline", "combo_index")
            if k in state}
        self.ts.upsert_automation_state("self", **keep)

    # ------------------------------------------------------------------ #
    # Tunnel management (live IG needs a public https video URL) -------- #
    def _ensure_tunnel(self) -> str:
        if self._tunnel_url:
            self._apply_public_url(self._tunnel_url); return self._tunnel_url
        port = self.cfg.fileserver_port
        if not _port_open(port):
            subprocess.Popen(
                [sys.executable, "services/fileserver_svc/main.py", str(port)],
                stdout=open("/tmp/reelforge_fileserver.log", "ab"),
                stderr=subprocess.STDOUT, start_new_session=True)
        url = _read_tunnel_url() or _start_cloudflared(self.cfg.cloudflared_bin, port)
        self._tunnel_url = url
        self._apply_public_url(url)
        log.info("automation.tunnel", url=url)
        return url

    def _apply_public_url(self, url: str) -> None:
        os.environ["REELFORGE__FILESERVER__PUBLIC_BASE_URL"] = url
        self.settings.fileserver.public_base_url = url
        from reelforge.data.store import reset_asset_store

        reset_asset_store()  # rebuild the singleton so signed_url(public=True) uses `url`


def _parse(iso: str) -> datetime:
    try:
        dt = datetime.fromisoformat((iso or "").replace("Z", "+00:00"))
    except ValueError:
        return datetime.now(timezone.utc)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _port_open(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def _read_tunnel_url(log_path: str = "/tmp/reelforge_cloudflared.log") -> str | None:
    p = Path(log_path)
    if not p.exists():
        return None
    import re

    m = re.search(r"https://[a-z0-9-]+\.trycloudflare\.com", p.read_text(errors="ignore"))
    return m.group(0) if m else None


def _start_cloudflared(bin_path: str, port: int, log_path: str = "/tmp/reelforge_cloudflared.log",
                       timeout_s: int = 25) -> str:
    import re

    logf = open(log_path, "ab")
    subprocess.Popen([bin_path, "tunnel", "--url", f"http://127.0.0.1:{port}"],
                     stdout=logf, stderr=subprocess.STDOUT, start_new_session=True)
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        url = _read_tunnel_url(log_path)
        if url:
            return url
        time.sleep(1)
    raise RuntimeError("cloudflared tunnel did not come up in time")
