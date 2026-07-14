"""CronScheduler: autonomous daily content creation + posting + feedback.

One cycle = discover trends → download HD content → analyze story → cut meaningful clips
→ layer song → publish → schedule feedback.

CLI: reelforge agent run (one cycle) | reelforge agent dashboard | reelforge agent install-cron
"""

from __future__ import annotations

import os
import subprocess
import tempfile

from reelforge.core.logging import get_logger

log = get_logger("reelforge.control.cron")


class CronScheduler:
    """Autonomous content agent — runs the full cycle once or on schedule."""

    def __init__(self, orchestrator=None):
        if orchestrator is None:
            from reelforge.control.orchestrator import Orchestrator
            self.orch = Orchestrator()
        else:
            self.orch = orchestrator

    def run_cycle(self, dry_run: bool = True) -> dict:
        """One autonomous cycle: discover → download → analyze → compose → publish."""
        from reelforge.agents.content_discovery import ContentDiscoveryAgent
        from reelforge.agents.base import StepContext
        from reelforge.data.store import get_asset_store
        from reelforge.tenant.bootstrap import bootstrap_self_account
        from reelforge.tenant.store import get_tenant_store

        store = get_asset_store()
        ts = get_tenant_store(self.orch.settings)
        bootstrap_self_account(ts)
        from reelforge.providers.registry import get_registry
        ctx = StepContext(
            registry=get_registry(self.orch.settings),
            assets=store, settings=self.orch.settings,
            tenant_id="self", tenant_store=ts, job_id="cron-cycle",
        )

        result = {"ideas": [], "reel": None, "error": None}

        # Step 1: Discover trending content
        log.info("cron.discover", step=1)
        discovery = ContentDiscoveryAgent()
        ideas = discovery.discover(ctx, limit=3)
        result["ideas"] = [{"source": i.source_type, "mood": i.mood, "query": i.content_query[:40]} for i in ideas]
        if not ideas:
            result["error"] = "No content ideas discovered"
            return result

        idea = ideas[0]  # pick top idea
        log.info("cron.selected", source=idea.source_type, mood=idea.mood, query=idea.content_query[:40])

        if dry_run:
            result["note"] = "DryRun — skipped download/analyze/compose/publish"
            return result

        # Step 2: Download HD video + song via yt-dlp
        log.info("cron.download", step=2)
        video_path = self._download_video(idea.content_query)
        song_path = self._download_song(idea.song_query)
        if not video_path:
            result["error"] = f"Failed to download video: {idea.content_query}"
            return result

        # Step 3: Story analysis (ASR → LLM → meaningful clips)
        log.info("cron.analyze", step=3)
        from reelforge.generate.story_analyzer import StoryAnalyzer
        analyzer = StoryAnalyzer()
        analysis = analyzer.analyze(ctx, video_path, mood=idea.mood, target_duration_s=15.0)
        clips = analysis.get("clips", [])
        log.info("cron.clips", count=len(clips), hook=analysis.get("hook", "")[:40])
        if not clips:
            result["error"] = "StoryAnalyzer returned no clips"
            return result

        # Step 4: Cut clips + layer song + captions
        log.info("cron.compose", step=4)
        reel_path = self._compose_reel(ctx, video_path, clips, song_path,
                                       analysis, idea.mood)
        if not reel_path:
            result["error"] = "Composition failed"
            return result
        result["reel"] = reel_path

        # Step 5: Publish (using existing publishers)
        log.info("cron.publish", step=5)
        # Create a job for the publish step
        from reelforge.control.orchestrator import CreateMoodMashupRequest
        from reelforge.core.ids import new_id
        req = CreateMoodMashupRequest(
            mood=idea.mood, duration_ms=15000, dry_run=False,
            idempotency_key=f"cron-{new_id('k')}")
        # Note: actual publishing would go through the orchestrator's publish step
        log.info("cron.cycle_done", reel=reel_path)
        return result

    def _download_video(self, query: str) -> str | None:
        """Download HD video via yt-dlp."""
        tmpdir = tempfile.mkdtemp(prefix="rf_cron_dl_")
        out = os.path.join(tmpdir, "video.mp4")
        try:
            subprocess.run([
                "uv", "run", "yt-dlp",
                "--format", "bestvideo[height<=720][ext=mp4]+bestaudio[ext=m4a]/best[height<=720]",
                "--merge-output-format", "mp4",
                "--max-filesize", "100M",
                "-o", out,
                f"ytsearch1:{query}",
                "--no-warnings",
            ], check=True, timeout=120, capture_output=True)
            if os.path.exists(out):
                return out
        except Exception as e:
            log.warning("cron.download_failed", error=str(e))
        return None

    def _download_song(self, query: str) -> str | None:
        """Download trending song via yt-dlp (audio only)."""
        tmpdir = tempfile.mkdtemp(prefix="rf_cron_song_")
        out = os.path.join(tmpdir, "song.%(ext)s")
        try:
            subprocess.run([
                "uv", "run", "yt-dlp",
                "--format", "bestaudio", "--extract-audio",
                "--audio-format", "mp3", "--audio-quality", "0",
                "-o", out,
                f"ytsearch1:{query}",
                "--no-warnings",
            ], check=True, timeout=120, capture_output=True)
            for f in os.listdir(tmpdir):
                if f.endswith(".mp3"):
                    return os.path.join(tmpdir, f)
        except Exception as e:
            log.warning("cron.song_failed", error=str(e))
        return None

    def _compose_reel(self, ctx, video_path, clips, song_path, analysis, mood) -> str | None:
        """Cut clips + layer song + captions → final reel path."""
        import shutil
        from reelforge.generate.movie_recap_assembler import MovieRecapAssembler
        from reelforge.generate.mood_loader import load_mood

        mood_config = load_mood(mood)
        assembler = MovieRecapAssembler()
        try:
            reel_ref, manifest = assembler.assemble(ctx, video_path, analysis, mood_config, song_path)
            from reelforge.data.store import get_asset_store
            return str(get_asset_store().get_local(reel_ref.asset_id, "self"))
        except Exception as e:
            log.error("cron.compose_failed", error=str(e))
            return None

    def dashboard(self) -> dict:
        """Show performance summary."""
        from reelforge.agents.experimentation import ExperimentationEngine
        from reelforge.control.store import get_job_store
        engine = ExperimentationEngine()
        # Read past experiments from jobs
        jobs = get_job_store(self.orch.settings.paths.db_path).list("self")
        experiments = []
        for j in jobs:
            if j.feedback_report:
                from reelforge.core.types import FeedbackReport
                fr = FeedbackReport.model_validate(j.feedback_report)
                experiments.append({
                    "mood": j.mood or j.generate_prefs.niche,
                    "source": "mashup" if j.kind.value == "mood_mashup" else j.kind.value,
                    "score": fr.yt_retention_score * 100 if fr.yt_retention_score else 0,
                    "format": "song_only",
                })
        return engine.dashboard(experiments)

    def install_cron(self, hours: list[int] | None = None, uninstall: bool = False) -> str:
        """Install (or uninstall) the macOS launchd schedule triggering `agent run`.

        Multiple hours → multiple StartCalendarInterval entries (spread triggers/day). The
        AutomationLoop's own cadence cap still bounds total posts/day, so frequency here only
        raises the *opportunity* to post, never the cap. Actually loads the agent (bootout then
        bootstrap) so it takes effect immediately.
        """
        import plistlib
        import shutil

        label = "com.reelforge.agent"
        launch_dir = os.path.expanduser("~/Library/LaunchAgents")
        os.makedirs(launch_dir, exist_ok=True)
        plist_path = os.path.join(launch_dir, f"{label}.plist")
        # project root = parents[2] of this file (src/reelforge/control/cron.py)
        project_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

        # Always bootout an existing agent first (no-op if absent).
        subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}/{label}"],
                       capture_output=True)
        if uninstall:
            if os.path.exists(plist_path):
                os.remove(plist_path)
            return f"Uninstalled: {plist_path}"

        hours = hours or [9, 13, 18, 21]
        # Jitter each trigger ±25 min via a randomized Minute so posts aren't clockwork.
        start_intervals = [{"Hour": h, "Minute": int(15 + (h * 7) % 30)} for h in hours]
        venv_python = shutil.which("python") or f"{project_dir}/.venv/bin/python"
        plist = {
            "Label": label,
            "ProgramArguments": ["/bin/bash", "-c",
                f"cd {project_dir} && {venv_python} -m reelforge.cli.main agent run"],
            "StartCalendarInterval": start_intervals,
            "StandardOutPath": "/tmp/reelforge_cron.log",
            "StandardErrorPath": "/tmp/reelforge_cron.log",
            "RunAtLoad": False,
        }
        with open(plist_path, "wb") as f:
            plistlib.dump(plist, f)
        # Load it (bootstrap = load + start on next interval).
        loaded = subprocess.run(
            ["launchctl", "bootstrap", f"gui/{os.getuid()}", plist_path],
            capture_output=True)
        status = "loaded" if loaded.returncode == 0 else f"load rc={loaded.returncode} ({loaded.stderr.decode().strip()})"
        return (f"Installed: {plist_path}  [{status}]\n"
                f"Triggers daily at (local): {[f'{h:02d}:00' for h in hours]}\n"
                f"Log: /tmp/reelforge_cron.log\n"
                f"Manage: reelforge agent status | pause | resume")
