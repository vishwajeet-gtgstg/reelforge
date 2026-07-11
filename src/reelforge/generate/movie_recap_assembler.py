"""Movie recap assembler: cut emotional moments from full movie + voiceover + music → 30s reel.

Takes the MovieAnalyzer output (cut points + narration) and produces a real reel:
1. Cut movie at the specified timestamps
2. Generate Hinglish voiceover (TTS) for the narration
3. Layer the voiceover over the movie clips
4. Add emotional background music (from mood)
5. Color grade + caption overlay
6. Render 9:16, -14 LUFS

ALL ffmpeg isolated here.
"""

from __future__ import annotations

import os
import subprocess
import tempfile

from reelforge.core.logging import get_logger
from reelforge.core.types import AssetRef, Caption, ReelManifest

log = get_logger("reelforge.generate.recap")

REEL_W, REEL_H = 1080, 1920
LUFS = "loudnorm=I=-14:TP=-1:LRA=11"


class MovieRecapAssembler:
    """Assembles a movie recap: cut moments → voiceover → music → captions → final reel."""

    def assemble(self, ctx, movie_path: str, analysis: dict, mood_config,
                 music_path: str | None = None) -> tuple[AssetRef, ReelManifest]:
        """Returns (reel AssetRef, ReelManifest)."""
        moments = analysis.get("clips", analysis.get("moments", []))
        hook = analysis.get("hook", "")
        cta = analysis.get("cta", "Follow for more!")

        if not moments:
            log.warning("recap.no_moments")
            return self._placeholder(ctx, hook, cta), ReelManifest(
                source_job_id=ctx.job_id, width=REEL_W, height=REEL_H,
                hook={"text": hook}, cta={"text": cta}, language="hi")

        # Step 1: Cut movie clips at the specified timestamps
        clips = self._cut_moments(movie_path, moments)
        if not clips:
            log.warning("recap.cut_failed")
            return self._placeholder(ctx, hook, cta), ReelManifest(
                source_job_id=ctx.job_id, width=REEL_W, height=REEL_H,
                hook={"text": hook}, cta={"text": cta}, language="hi")

        # Step 2: Concatenate clips
        concatenated = self._concat(clips)
        if not concatenated:
            concatenated = clips[0]

        # Step 3: Generate voiceover from narration
        full_narration = hook + " " + " ".join(m.get("narration", "") for m in moments) + " " + cta
        vo_path = self._generate_vo(ctx, full_narration)

        # Step 4: Build captions from narration words
        captions = self._build_captions(hook, moments, cta)

        # Step 5: Layer VO + optional music + color grade + render
        dur_ms = int(sum(m.get("end_s", 0) - m.get("start_s", 0) for m in moments) * 1000) + 5000  # +hook/cta
        manifest = ReelManifest(
            source_job_id=ctx.job_id, sha256="pending", duration_ms=dur_ms, fps=24,
            width=REEL_W, height=REEL_H, lufs=-14.0, captions=captions,
            hook={"text": hook, "ms_range": [0, min(3000, dur_ms)], "kind": "hook"},
            cta={"text": cta, "ms_range": [max(0, dur_ms - 2500), dur_ms]},
            reframes=[{"ms_range": [0, dur_ms], "crop_x": 0.5, "crop_y": 0.45, "scale": 1.0}],
            language="hi", visual_effects={"progress_bar": True},
        )

        # Layer VO (and music if available) onto the concatenated video
        final_video = self._layer_audio(concatenated, vo_path, music_path, mood_config, dur_ms / 1000)

        # Render captions
        tmp = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False)
        tmp.close()
        from reelforge.render.ffmpeg_render import render_reel
        render_reel(
            source=final_video, clip_start_ms=0, clip_end_ms=dur_ms,
            manifest=manifest.model_dump(mode="json"),
            reframe={"crop_x": 0.5, "crop_y": 0.45, "scale": 1.0}, out_path=tmp.name)

        reel_ref = ctx.assets.put(
            tmp.name, tenant_id=ctx.tenant_id, kind="reel", mime="video/mp4",
            original_name=f"{manifest.reel_id}.mp4", duration_ms=dur_ms,
            width=REEL_W, height=REEL_H, move=True)
        manifest.sha256 = reel_ref.asset_id

        from reelforge.render import measure_lufs
        manifest.lufs = measure_lufs(ctx.assets.get_local(reel_ref.asset_id, ctx.tenant_id))
        log.info("recap.assemble_done", reel=reel_ref.asset_id[:12], moments=len(moments),
                 duration_ms=dur_ms)
        return reel_ref, manifest

    def _cut_moments(self, movie_path: str, moments: list[dict]) -> list[str]:
        """Cut the movie at each moment's start_s/end_s → list of clip paths."""
        # Probe video duration to clamp timestamps (LLM may hallucinate beyond it)
        try:
            video_dur = float(subprocess.check_output(
                ["ffprobe", "-v", "error", "-show_entries", "format=duration",
                 "-of", "csv=p=0", movie_path], timeout=10).decode().strip())
        except Exception:
            video_dur = 999.0

        tmpdir = tempfile.mkdtemp(prefix="rf_recap_")
        clips = []
        for i, m in enumerate(moments):
            start = max(0, float(m.get("start_s", 0)))
            # CLAMP: never exceed video duration
            start = min(start, max(0, video_dur - 4))
            end = float(m.get("end_s", start + 4))
            # LLM returns points or ranges beyond video → auto-fix
            if end - start < 1.0:
                end = start + 4.0
            end = min(end, start + 5.0, video_dur)  # cap at 5s + video end
            clip = os.path.join(tmpdir, f"moment_{i}.mp4")
            try:
                subprocess.run(
                    ["ffmpeg", "-y", "-loglevel", "error",
                     "-ss", f"{start:.1f}", "-to", f"{end:.1f}",
                     "-i", movie_path,
                     "-vf", f"scale={REEL_W}:{REEL_H}:force_original_aspect_ratio=increase,"
                            f"crop={REEL_W}:{REEL_H}",
                     "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "24",
                     "-an", clip],
                    check=True, timeout=60)
                clips.append(clip)
            except Exception as e:  # noqa: BLE001
                log.warning("recap.cut_failed", moment=i, error=str(e))
        log.info("recap.cut", moments=len(moments), clips=len(clips))
        return clips

    def _concat(self, clips: list[str]) -> str | None:
        """Concatenate clips with xfade transitions."""
        if len(clips) <= 1:
            return clips[0] if clips else None
        tmpdir = tempfile.mkdtemp(prefix="rf_rconcat_")
        list_file = os.path.join(tmpdir, "list.txt")
        with open(list_file, "w") as f:
            for c in clips:
                f.write(f"file '{c}'\n")
        out = os.path.join(tmpdir, "concat.mp4")
        try:
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
                 "-i", list_file, "-c", "copy", out],
                check=True, timeout=60)
            return out if os.path.exists(out) else None
        except Exception:
            return None

    def _generate_vo(self, ctx, narration: str) -> str | None:
        """Generate voiceover via TTS (ElevenLabs or say)."""
        from reelforge.providers.base import Capability
        try:
            tts = ctx.registry.get(Capability.TTS)
            vo_ref = tts.synthesize(narration)
            return str(ctx.assets.get_local(vo_ref.asset_id, ctx.tenant_id))
        except Exception as e:  # noqa: BLE001
            log.warning("recap.vo_failed", error=str(e))
            return None

    def _build_captions(self, hook: str, moments: list[dict], cta: str) -> list[Caption]:
        """Build timed captions from the narration."""
        captions = []
        offset = 0
        per_word_ms = 350
        for text in [hook] + [m.get("narration", "") for m in moments] + [cta]:
            words = text.split()
            if not words:
                continue
            chunk_size = 3
            for i in range(0, len(words), chunk_size):
                chunk = words[i:i + chunk_size]
                start = offset + (i // chunk_size) * chunk_size * per_word_ms
                end = start + len(chunk) * per_word_ms
                captions.append(Caption(
                    start_ms=start, end_ms=end, words=chunk,
                    word_times=[[start + j * per_word_ms, start + (j + 1) * per_word_ms]
                                for j in range(len(chunk))],
                    style="word_karaoke", face_safe=True,
                ))
            offset += len(words) * per_word_ms
        return captions

    def _layer_audio(self, video: str, vo_path: str | None, music_path: str | None,
                     mood_config, duration_s: float) -> str:
        """Layer VO + optional music onto the video with loudnorm."""
        tmp = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False)
        tmp.close()
        color = ""
        if mood_config and mood_config.color_grade:
            cg = mood_config.color_grade
            color = f",eq=saturation={cg.get('saturation', 1.0)}:contrast={cg.get('contrast', 1.0)}"

        try:
            if vo_path and music_path:
                subprocess.run(
                    ["ffmpeg", "-y", "-loglevel", "error",
                     "-i", video, "-i", vo_path, "-i", music_path,
                     "-filter_complex",
                     f"[1:a]{LUFS}[vo];[2:a]volume=0.15,aloop=loop=-1:size=2e9[m];"
                     f"[vo][m]amix=inputs=2:duration=first:dropout_transition=0[a]",
                     "-map", "0:v", "-map", "[a]",
                     "-vf", f"scale={REEL_W}:{REEL_H}:force_original_aspect_ratio=increase,crop={REEL_W}:{REEL_H}{color}",
                     "-c:v", "libx264", "-pix_fmt", "yuv420p",
                     "-c:a", "aac", "-b:a", "128k", "-t", f"{duration_s:.1f}", tmp.name],
                    check=True, timeout=120)
            elif vo_path:
                subprocess.run(
                    ["ffmpeg", "-y", "-loglevel", "error",
                     "-i", video, "-i", vo_path,
                     "-filter_complex", f"[1:a]{LUFS}[a]",
                     "-map", "0:v", "-map", "[a]",
                     "-vf", f"scale={REEL_W}:{REEL_H}:force_original_aspect_ratio=increase,crop={REEL_W}:{REEL_H}{color}",
                     "-c:v", "libx264", "-pix_fmt", "yuv420p",
                     "-c:a", "aac", "-b:a", "128k", "-shortest", tmp.name],
                    check=True, timeout=120)
            else:
                # No VO, no music — just the video with color grade
                subprocess.run(
                    ["ffmpeg", "-y", "-loglevel", "error", "-i", video,
                     "-vf", f"scale={REEL_W}:{REEL_H}:force_original_aspect_ratio=increase,crop={REEL_W}:{REEL_H}{color}",
                     "-c:v", "libx264", "-pix_fmt", "yuv420p",
                     "-t", f"{duration_s:.1f}", tmp.name],
                    check=True, timeout=120)
            return tmp.name
        except Exception as e:  # noqa: BLE001
            log.warning("recap.layer_failed", error=str(e))
            return video

    def _placeholder(self, ctx, hook: str, cta: str) -> AssetRef:
        from reelforge.providers.dryrun import _placeholder_asset
        ref = _placeholder_asset(
            tenant_id=ctx.tenant_id, kind="reel", mime="video/mp4",
            name="dryrun_recap.mp4",
            payload=b"\x00\x00\x00\x18ftyp" + hook.encode()[:48])
        ref.width, ref.height = REEL_W, REEL_H
        return ref
