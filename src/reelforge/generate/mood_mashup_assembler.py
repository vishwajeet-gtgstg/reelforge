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

        # Channel branding hook: written as a prominent, full-duration overlay (and spoken via
        # TTS at the start) so the catchphrase repeats every reel for brand recall. Falls back
        # to a mood caption when no hook is configured.
        hook_text = (ctx.settings.automation.hook_text or "").strip()
        _hook_txt = hook_text.upper() if hook_text else (
            mood_config.caption_text_examples[0] if mood_config else "")
        _hook_range = [0, dur] if hook_text else [0, min(3000, dur)]

        # Build manifest
        manifest = ReelManifest(
            source_job_id=ctx.job_id, sha256="pending", duration_ms=dur, fps=24,
            width=REEL_W, height=REEL_H, lufs=-14.0, captions=captions,
            hook={"text": _hook_txt, "ms_range": _hook_range,
                  "kind": "brand" if hook_text else "lyrics"},
            cta={"text": "Follow for more!", "ms_range": [max(0, dur - 2500), dur]},
            reframes=[{"ms_range": [0, dur], "crop_x": 0.5, "crop_y": 0.45, "scale": 1.0}],
            language="hi",
            visual_effects={"progress_bar": True},
        )

        # In DryRun or when no scene video, produce a test-pattern base + music
        scene_video = self._get_scene_video(ctx, scene)
        if scene_video:
            scene_video = self._trim_intro(scene_video, skip_s=2.5)  # drop studio logos/intro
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

        # Step 1: Cut scene at beat boundaries — offset beats to the scene's most engaging
        # window so the reel opens on meaningful action, not the slow trailer setup.
        scene_offset = self._best_scene_start(scene_video, dur / 1000) if scene_video else 0.0
        hook_start = self._song_hook_start(music_audio) if music_audio else 0.0
        beats = [b + scene_offset for b in beat_info.beat_times]
        cut_clips = self._cut_at_beats(scene_video, beats, dur / 1000)

        # Step 2: Concatenate cut clips
        concatenated = self._concat_clips(cut_clips)
        if not concatenated:
            concatenated = scene_video

        # Step 3: Layer music — song as a LOW bed starting at its hook, under the scene's
        # clear dialogue audio.
        color_filter = self._color_grade(mood_config) if mood_config else ""
        with_music = self._layer_music(concatenated, music_audio, color_filter, dur / 1000,
                                       hook_start=hook_start)
        # Spoken branding hook: TTS the catchphrase + mix it prominently at the very start.
        if hook_text:
            hook_audio = self._hook_tts(ctx, hook_text)
            if hook_audio:
                with_music = self._overlay_hook_voice(with_music, hook_audio)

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
            # HD source: prefer 1080p mp4 (was 720p). The reel renders at 1080x1920, so a 1080p
            # source keeps it genuinely HD instead of upscaled.
            subprocess.run(
                ["yt-dlp", "-f",
                 "bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/bestvideo[height<=1080]/best[height<=1080]",
                 "--merge-output-format", "mp4", "-o", out_template,
                 "--no-playlist", url],
                check=True, timeout=180, capture_output=True)
            for f in os.listdir(tmpdir):
                if f.startswith("trailer"):
                    return os.path.join(tmpdir, f)
        except Exception as e:  # noqa: BLE001
            log.warning("mashup.trailer_download_failed", error=str(e))
        return None

    def _get_music_audio(self, ctx, track: TrackRef) -> str | None:
        """Get a usable audio clip: preview_url if present, else yt-dlp search.

        Last.fm (the free provider) returns no preview_url, so without the yt-dlp fallback
        the mashup would ship silent. We search "<name> <artist>" and extract the audio.
        """
        if track.preview_url:
            import httpx
            tmp = tempfile.NamedTemporaryFile(suffix=".mp3", delete=False)
            tmp.close()
            try:
                r = httpx.get(track.preview_url, timeout=30, follow_redirects=True)
                if r.status_code < 400:
                    with open(tmp.name, "wb") as f:
                        f.write(r.content)
                    return tmp.name
            except Exception:  # noqa: BLE001
                pass
        return self._download_song_ytdlp(track)

    def _download_song_ytdlp(self, track: TrackRef) -> str | None:
        """Fallback: fetch the track audio via yt-dlp (search name+artist, extract mp3)."""
        if not shutil.which("yt-dlp") or not track.name:
            log.warning("mashup.song_unavailable", name=track.name, reason="no yt-dlp / no name")
            return None
        query = f"{track.name} {track.artist}".strip()
        tmpdir = tempfile.mkdtemp(prefix="rf_song_")
        out_template = os.path.join(tmpdir, "song.%(ext)s")
        # yt-dlp searches can fail transiently (throttling / no result) — retry once so the
        # mashup doesn't silently ship without a song.
        for attempt in (1, 2):
            try:
                subprocess.run(
                    ["yt-dlp", "-f", "bestaudio", "--extract-audio", "--audio-format", "mp3",
                     "--audio-quality", "0", "--no-playlist", "--default-search", "ytsearch1",
                     "-o", out_template, query],
                    check=True, timeout=120, capture_output=True)
                for f in os.listdir(tmpdir):
                    if f.endswith(".mp3"):
                        log.info("mashup.song_via_ytdlp", query=query, attempt=attempt)
                        return os.path.join(tmpdir, f)
            except Exception as e:  # noqa: BLE001
                log.warning("mashup.song_download_failed", query=query, attempt=attempt, error=str(e))
        return None

    def _trim_intro(self, video: str, skip_s: float = 2.5) -> str:
        """Drop the first few seconds (studio logos / title cards) so the reel opens on a scene.

        Falls back to the original on any ffmpeg error.
        """
        tmp = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False)
        tmp.close()
        try:
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{skip_s}", "-i", video,
                 "-c", "copy", "-avoid_negative_ts", "make_zero", tmp.name],
                check=True, timeout=60)
            return tmp.name
        except Exception:  # noqa: BLE001
            return video

    def _song_hook_start(self, music_path: str, window_s: float = 30.0) -> float:
        """Estimate the song's hook/trending start = onset of its loudest ~30s window.

        The loudest window is usually the chorus/drop (the part everyone recognizes), so the
        reel opens on the trending section instead of the intro "tune". Falls back to 0.
        """
        try:
            import librosa
            import numpy as np
            y, sr = librosa.load(music_path, sr=22050, mono=True, duration=180)
            win = int(window_s * sr)
            if len(y) <= win:
                return 0.0
            stride = int(5 * sr)
            best_e, best_t = -1.0, 0.0
            for i in range(0, len(y) - win, stride):
                e = float(np.sqrt(np.mean(np.square(y[i:i + win]))))
                if e > best_e:
                    best_e, best_t = e, i / sr
            log.info("mashup.song_hook", start_s=round(best_t, 1), energy=round(best_e, 3))
            return best_t
        except Exception as e:  # noqa: BLE001
            log.warning("mashup.hook_detect_failed", error=str(e))
            return 0.0

    def _best_scene_start(self, scene_video: str, window_s: float = 30.0) -> float:
        """Find the start of the most energetic ~30s window of the scene's audio.

        Trailers open with slow setup; this lands the cut on the busiest/most-active window
        (action, dialogue, emotion) so the 30s is meaningful, not the dull intro.
        """
        try:
            import librosa
            import numpy as np
            y, sr = librosa.load(scene_video, sr=22050, mono=True, duration=180)
            win = int(window_s * sr)
            if len(y) <= win:
                return 0.0
            stride = int(5 * sr)
            best_e, best_t = -1.0, 0.0
            for i in range(0, len(y) - win, stride):
                e = float(np.sqrt(np.mean(np.square(y[i:i + win]))))
                if e > best_e:
                    best_e, best_t = e, i / sr
            log.info("mashup.scene_window", start_s=round(best_t, 1), energy=round(best_e, 3))
            return best_t
        except Exception as e:  # noqa: BLE001
            log.warning("mashup.scene_window_failed", error=str(e))
            return 0.0

    def _hook_tts(self, ctx, text: str) -> str | None:
        """Synthesize the branding hook via TTS → local audio path (None on failure)."""
        try:
            from reelforge.providers.base import Capability
            tts = ctx.registry.get(Capability.TTS)
            ref = tts.synthesize(text)
            log.info("mashup.hook_tts_ok", text=text[:40])
            return str(ctx.assets.get_local(ref.asset_id, ctx.tenant_id))
        except Exception as e:  # noqa: BLE001
            log.warning("mashup.hook_tts_failed", error=str(e))
            return None

    def _overlay_hook_voice(self, video: str, hook_audio: str) -> str:
        """Mix the spoken hook prominently at the start, over the scene+song bed."""
        tmp = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False)
        tmp.close()
        try:
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error", "-i", video, "-i", hook_audio,
                 "-filter_complex",
                 "[1:a]volume=1.7[h];[0:a][h]amix=inputs=2:duration=first:normalize=0[a]",
                 "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "128k",
                 tmp.name],
                check=True, timeout=120)
            return tmp.name
        except Exception as e:  # noqa: BLE001
            log.warning("mashup.hook_overlay_failed", error=str(e))
            return video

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
        # Space cuts >=1s apart and cover the full target duration (was capped at ~15 segments).
        clips = cut_at_beats(video, beat_times, target_dur_s=max_dur)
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
                     duration_s: float, hook_start: float = 0.0) -> str:
        """Layer the song as a LOW background bed under the scene's own audio.

        Keeps the scene's dialogue/content CLEAR (loudnorm -14 LUFS) and adds the song quietly
        (volume ~0.22) starting at its hook, so "what they're saying" stays audible instead of
        being drowned out or replaced. Falls back to scene-only on any ffmpeg error.
        """
        tmp = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False)
        tmp.close()
        # Fit only (no crop) — the final blur-fill framing happens in render_reel.
        vf = f"scale={REEL_W}:{REEL_H}:force_original_aspect_ratio=decrease,setsar=1"
        if color_filter:
            vf += f",{color_filter}"
        # Scene audio kept clear; song trimmed to start at its hook, turned low, looped to dur.
        fc = (
            f"[0:a]loudnorm=I=-14:TP=-1:LRA=11[voice];"
            f"[1:a]atrim=start={hook_start:.2f},asetpts=N/SR/TB,volume=0.22,"
            f"aloop=loop=-1:size=2e9,atrim=0:{duration_s}[bed];"
            f"[voice][bed]amix=inputs=2:duration=first:normalize=0[a]"
        )
        try:
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error",
                 "-i", video, "-i", music,
                 "-filter_complex", fc,
                 "-map", "0:v", "-map", "[a]",
                 "-vf", vf,
                 "-c:v", "libx264", "-pix_fmt", "yuv420p",
                 "-c:a", "aac", "-b:a", "128k",
                 "-t", f"{duration_s:.1f}", tmp.name],
                check=True, timeout=180)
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
