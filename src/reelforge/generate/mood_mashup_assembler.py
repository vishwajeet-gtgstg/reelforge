"""Mood mashup assembler: movie scenes + music track → beat-synced emotional reel.

Combines the TimelineAssembler pattern with beat-synced cutting and mood color grading.
ALL ffmpeg lives here. Steps:
  1. Download music preview + scene trailer
  2. Analyze beats from the music
  3. Cut the scene at beat boundaries
  4. Layer music over cut scenes (with sidechain ducking if dialogue)
  5. Apply mood color grading (saturation/temperature)
  6. Caption overlay (song lyrics / emotional quotes)
  7. Render 9:16, -14 LUFS
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile

from reelforge.core.logging import get_logger
from reelforge.core.types import AssetRef, BeatInfo, Caption, ReelManifest, SceneRef, TrackRef

log = get_logger("reelforge.generate.mashup")

REEL_W, REEL_H = 1080, 1920
LUFS = "loudnorm=I=-14:TP=-1:LRA=11"


class MoodMashupAssembler:
    """Assembles a mood mashup reel: scene + music → beat-synced video."""

    def assemble(self, ctx, scene: SceneRef, track: TrackRef,
                beat_info: BeatInfo, mood_config, captions: list,
                target_duration_ms: int) -> tuple[AssetRef, ReelManifest]:
        """Returns (reel AssetRef, ReelManifest)."""
        from reelforge.render import measure_lufs, render_reel

        dur = target_duration_ms or 30_000

        # Build manifest
        manifest = ReelManifest(
            source_job_id=ctx.job_id, sha256="pending", duration_ms=dur, fps=24,
            width=REEL_W, height=REEL_H, lufs=-14.0, captions=captions,
            hook={"text": mood_config.caption_text_examples[0] if mood_config else "",
                  "ms_range": [0, min(3000, dur)], "kind": "lyrics"},
            cta={"text": "Follow for more!", "ms_range": [max(0, dur - 2500), dur]},
            reframes=[{"ms_range": [0, dur], "crop_x": 0.5, "crop_y": 0.45, "scale": 1.0}],
            language="hi",
            visual_effects={"progress_bar": True},
        )

        # In DryRun or when no scene video, produce a test-pattern base + music
        scene_video = self._get_scene_video(ctx, scene)
        music_audio = self._get_music_audio(ctx, track)

        if not scene_video or not music_audio:
            log.warning("mashup.missing_assets", has_scene=bool(scene_video),
                        has_music=bool(music_audio))
            # If no scene video, generate a test-pattern base
            if not scene_video:
                scene_video = self._test_pattern(ctx, dur / 1000)
            # If no music, still produce a real reel (scene + color grade + captions, no music layer)
            if not music_audio:
                # Render the scene with mood color grade + captions (no music)
                color_filter = self._color_grade(mood_config) if mood_config else ""
                tmp = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False)
                tmp.close()
                from reelforge.render.ffmpeg_render import render_reel
                render_reel(
                    source=scene_video, clip_start_ms=0, clip_end_ms=dur,
                    manifest=manifest.model_dump(mode="json"),
                    reframe={"crop_x": 0.5, "crop_y": 0.45, "scale": 1.0}, out_path=tmp.name)
                reel_ref = ctx.assets.put(
                    tmp.name, tenant_id=ctx.tenant_id, kind="reel", mime="video/mp4",
                    original_name=f"{manifest.reel_id}.mp4", duration_ms=dur,
                    width=REEL_W, height=REEL_H, move=True)
                manifest.sha256 = reel_ref.asset_id
                log.info("mashup.assemble_no_music", reel=reel_ref.asset_id[:12],
                         note="scene + captions only (no music preview available)")
                return reel_ref, manifest

        # Step 1: Cut scene at beat boundaries
        cut_clips = self._cut_at_beats(scene_video, beat_info.beat_times, dur / 1000)

        # Step 2: Concatenate cut clips
        concatenated = self._concat_clips(cut_clips)
        if not concatenated:
            concatenated = scene_video

        # Step 3: Layer music onto the concatenated video
        color_filter = self._color_grade(mood_config) if mood_config else ""
        with_music = self._layer_music(concatenated, music_audio, color_filter, dur / 1000)

        # Step 4: Render captions onto the final video
        tmp = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False)
        tmp.close()
        from reelforge.render.ffmpeg_render import render_reel
        render_reel(
            source=with_music, clip_start_ms=0, clip_end_ms=dur,
            manifest=manifest.model_dump(mode="json"),
            reframe={"crop_x": 0.5, "crop_y": 0.45, "scale": 1.0}, out_path=tmp.name)

        reel_ref = ctx.assets.put(
            tmp.name, tenant_id=ctx.tenant_id, kind="reel", mime="video/mp4",
            original_name=f"{manifest.reel_id}.mp4", duration_ms=dur,
            width=REEL_W, height=REEL_H, move=True)
        manifest.sha256 = reel_ref.asset_id
        manifest.lufs = measure_lufs(ctx.assets.get_local(reel_ref.asset_id, ctx.tenant_id))
        log.info("mashup.assemble_done", reel=reel_ref.asset_id[:12], mood=mood_config.name if mood_config else "?")
        return reel_ref, manifest

    def _get_scene_video(self, ctx, scene: SceneRef) -> str | None:
        """Get the local scene video path. Downloads trailer if needed."""
        if scene.video_path and os.path.exists(scene.video_path):
            return scene.video_path
        if scene.trailer_url:
            return self._download_trailer(ctx, scene.trailer_url)
        return None

    def _download_trailer(self, ctx, url: str) -> str | None:
        """Download a YouTube trailer via yt-dlp (if available)."""
        if not shutil.which("yt-dlp"):
            log.warning("mashup.yt_dlp_missing")
            return None
        tmpdir = tempfile.mkdtemp(prefix="rf_trailer_")
        out_template = os.path.join(tmpdir, "trailer.%(ext)s")
        try:
            subprocess.run(
                ["yt-dlp", "-f", "mp4[height<=720]", "-o", out_template,
                 "--no-playlist", url],
                check=True, timeout=120, capture_output=True)
            for f in os.listdir(tmpdir):
                if f.startswith("trailer"):
                    return os.path.join(tmpdir, f)
        except Exception as e:  # noqa: BLE001
            log.warning("mashup.trailer_download_failed", error=str(e))
        return None

    def _get_music_audio(self, ctx, track: TrackRef) -> str | None:
        """Download the 30s preview clip from Spotify."""
        if not track.preview_url:
            return None
        import httpx
        tmp = tempfile.NamedTemporaryFile(suffix=".mp3", delete=False)
        tmp.close()
        try:
            r = httpx.get(track.preview_url, timeout=30, follow_redirects=True)
            if r.status_code >= 400:
                return None
            with open(tmp.name, "wb") as f:
                f.write(r.content)
            return tmp.name
        except Exception:
            return None

    def _test_pattern(self, ctx, duration_s: float) -> str:
        """Generate a 9:16 test-pattern video for fallback."""
        tmp = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False)
        tmp.close()
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi",
             "-i", f"testsrc=size={REEL_W}x{REEL_H}:rate=24",
             "-t", f"{duration_s:.1f}", "-pix_fmt", "yuv420p", tmp.name],
            check=True, timeout=60)
        return tmp.name

    def _cut_at_beats(self, video: str, beat_times: list[float], max_dur: float) -> list[str]:
        """Cut video into segments at beat timestamps, totaling ~max_dur seconds."""
        from reelforge.render.beat_sync import cut_at_beats
        max_segments = max(2, int(max_dur / 2.0))
        clips = cut_at_beats(video, beat_times, max_segments=max_segments)
        return clips

    def _concat_clips(self, clips: list[str]) -> str | None:
        """Concatenate clips into one continuous video."""
        if len(clips) <= 1:
            return clips[0] if clips else None
        tmpdir = tempfile.mkdtemp(prefix="rf_mconcat_")
        list_file = os.path.join(tmpdir, "list.txt")
        with open(list_file, "w") as f:
            for c in clips:
                f.write(f"file '{c}'\n")
        out = os.path.join(tmpdir, "out.mp4")
        try:
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
                 "-i", list_file, "-c", "copy", out],
                check=True, timeout=60)
            return out if os.path.exists(out) else None
        except Exception:
            return None

    def _color_grade(self, mood_config) -> str:
        """Build an ffmpeg color-grade filter from mood config."""
        cg = mood_config.color_grade if mood_config else {}
        sat = cg.get("saturation", 1.0)
        contrast = cg.get("contrast", 1.0)
        temp = cg.get("temperature", "neutral")
        filters = [f"eq=saturation={sat}:contrast={contrast}"]
        if temp == "cool":
            filters.append("colortemperature=3000")
        elif temp == "warm":
            filters.append("colortemperature=6500")
        return ",".join(filters)

    def _layer_music(self, video: str, music: str, color_filter: str,
                     duration_s: float) -> str:
        """Layer music onto video with optional color grading + loudnorm."""
        tmp = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False)
        tmp.close()
        vf = f"scale={REEL_W}:{REEL_H}:force_original_aspect_ratio=increase,crop={REEL_W}:{REEL_H}"
        if color_filter:
            vf += f",{color_filter}"
        try:
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error",
                 "-i", video, "-i", music,
                 "-filter_complex",
                 f"[1:a]aloop=loop=-1:size=2e9,atrim=0:{duration_s},{LUFS}[a]",
                 "-map", "0:v", "-map", "[a]",
                 "-vf", vf,
                 "-c:v", "libx264", "-pix_fmt", "yuv420p",
                 "-c:a", "aac", "-b:a", "128k",
                 "-t", f"{duration_s:.1f}", tmp.name],
                check=True, timeout=120)
            return tmp.name
        except Exception as e:  # noqa: BLE001
            log.warning("mashup.layer_failed", error=str(e))
            return video

    def _placeholder(self, ctx, manifest: ReelManifest) -> AssetRef:
        from reelforge.providers.dryrun import _placeholder_asset
        ref = _placeholder_asset(
            tenant_id=ctx.tenant_id, kind="reel", mime="video/mp4",
            name=f"{manifest.reel_id}.mp4",
            payload=b"\x00\x00\x00\x18ftyp" + b"dryrun-mashup")
        ref.width, ref.height = REEL_W, REEL_H
        return ref
