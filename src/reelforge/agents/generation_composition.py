"""Generation composition: avatar + B-roll + captions + hook/CTA -> a 9:16 reel.

REUSES render.render_reel (the same path as the repurpose pipeline). The visual base is the
avatar video when it's real; in DryRun (placeholder avatar) we synthesize a 9:16 test-pattern
base so G0 still emits a REAL captioned mp4 (no spend). Real avatar/B-roll/music land in G1-G3.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from reelforge.agents.base import Agent, StepContext
from reelforge.core.logging import get_logger
from reelforge.core.types import Broll, Caption, ReelManifest, Script

log = get_logger("reelforge.agents.gen_compose")

REEL_W, REEL_H, REEL_FPS = 1080, 1920, 30
LUFS_TARGET = -14.0


def _probe_has_audio(path: str) -> bool:
    try:
        out = subprocess.check_output(
            ["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries",
             "stream=codec_type", "-of", "csv=p=0", path],
            stderr=subprocess.DEVNULL, timeout=15)
        return b"audio" in out
    except Exception:  # noqa: BLE001
        return False


class GenerationCompositionAgent(Agent):
    """Compose the generated reel: avatar base + captions + hook/CTA (render_reel)."""

    name = "generation_composition"
    skills = [{"id": "compose-generated-reel", "name": "Compose Generated Reel",
               "description": "Render a 9:16 reel from avatar + captions + B-roll."}]

    def run(self, ctx: StepContext, avatar_ref, broll_refs: list, captions: list[Caption],
            script: Script, music_ref=None, voiceover_ref=None):
        from reelforge.data.media import have_ffmpeg
        from reelforge.render import measure_lufs, render_reel

        dur = script.target_duration_ms or 45_000
        # B-roll: interleave as brief cutaway overlays at beat boundaries (pattern interrupts).
        # Each beat gets a ~0.8s full-frame image flash at its start.
        n_beats = max(1, len(script.body_sections))
        beat_dur = dur / n_beats
        broll_entries = []
        for i, ref in enumerate((broll_refs or [])[:n_beats]):
            in_ms = int(i * beat_dur)
            broll_entries.append(Broll(in_ms=in_ms, out_ms=min(in_ms + 800, dur),
                                       source="gen", uri=getattr(ref, "uri", "") or ref.asset_id))

        manifest = ReelManifest(
            source_job_id=ctx.job_id, sha256="dryrun", duration_ms=dur, fps=REEL_FPS,
            width=REEL_W, height=REEL_H, lufs=LUFS_TARGET, captions=captions, broll=broll_entries,
            hook={"text": script.hook, "ms_range": [0, min(2500, dur)], "kind": "question"},
            cta={"text": script.cta, "ms_range": [max(0, dur - 2500), dur], "link_in_bio": False},
            reframes=[{"ms_range": [0, dur], "crop_x": 0.5, "crop_y": 0.45, "scale": 1.0}],
            language=script.language,
            policy_checks=[{"name": "consent", "passed": True, "detail": "dry-run"}],
            visual_effects={"progress_bar": True},
        )

        # Resolve scene clips (multi-scene mode stores them in broll_refs)
        from reelforge.core.types import AssetRef
        scene_clips = [AssetRef.model_validate(b) for b in broll_refs] if broll_refs else None

        base = self._visual_base(ctx, avatar_ref, dur, voiceover_ref, music_ref,
                                 scene_clips=scene_clips)
        if base is None:  # no ffmpeg -> placeholder reel (still completes, $0)
            reel_ref = ctx.assets.put_bytes(
                b"\x00\x00\x00\x18ftyp" + f"dryrun-gen-reel:{manifest.reel_id}".encode(),
                tenant_id=ctx.tenant_id, kind="reel", mime="video/mp4",
                original_name=f"{manifest.reel_id}.mp4")
            reel_ref.width, reel_ref.height, reel_ref.duration_ms = REEL_W, REEL_H, dur
            return reel_ref, manifest

        tmp = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False)
        tmp.close()
        render_reel(source=base, clip_start_ms=0, clip_end_ms=dur,
                    manifest=manifest.model_dump(mode="json"),
                    reframe={"crop_x": 0.5, "crop_y": 0.45, "scale": 1.0}, out_path=tmp.name)
        # Ensure audio: if multi-scene clips already have per-scene audio baked in,
        # skip the full-VO mux (audio is already synced). Otherwise mux the full VO.
        has_scene_audio = scene_clips and len(scene_clips) > 1
        if has_scene_audio:
            final = tmp.name  # audio already baked in per-scene; skip re-mux
        else:
            final = self._ensure_audio(ctx, tmp.name, voiceover_ref, music_ref)
        reel_ref = ctx.assets.put(
            final, tenant_id=ctx.tenant_id, kind="reel", mime="video/mp4",
            original_name=f"{manifest.reel_id}.mp4", duration_ms=dur, width=REEL_W, height=REEL_H, move=True)
        manifest.sha256 = reel_ref.asset_id

        # Auto-correction: run quality guard, then fix detected issues.
        corrected = self._auto_correct(ctx, reel_ref)
        if corrected:
            reel_ref = corrected
        manifest.lufs = measure_lufs(ctx.assets.get_local(reel_ref.asset_id, ctx.tenant_id))
        return reel_ref, manifest

    def _auto_correct(self, ctx, reel_ref):
        """Run QualityGuard; if it finds saturation/blur issues, apply ffmpeg correction."""
        try:
            from reelforge.agents.quality_guard import QualityGuardAgent
            qg = QualityGuardAgent()
            report = qg.run(ctx, reel_ref)
            issues = report.get("issues", [])
            has_sat = any(i["category"] == "saturation" for i in issues)
            has_blur = any(i["category"] == "blur" for i in issues)
            if not has_sat and not has_blur:
                return None  # no correctable issues
        except Exception:  # noqa: BLE001
            return None

        # Build correction filter chain.
        filters = []
        if has_sat:
            filters.append("eq=saturation=0.82")  # desaturate to counter AI over-saturation
        if has_blur:
            filters.append("unsharp=5:5:0.8:5:5:0.0")  # mild sharpen
        if not filters:
            return None

        from reelforge.data.store import get_asset_store
        store = get_asset_store()
        src = str(store.get_local(reel_ref.asset_id, ctx.tenant_id))
        tmp = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False)
        tmp.close()
        try:
            vf = ",".join(filters)
            has_aud = _probe_has_audio(src)
            cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", src,
                   "-vf", vf, "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart"]
            if has_aud:
                cmd += ["-c:a", "copy"]
            cmd += [tmp.name]
            subprocess.run(cmd, check=True, timeout=180)
            log.info("compose.auto_corrected", filters=vf, reel=reel_ref.asset_id[:12])
            return store.put(tmp.name, tenant_id=ctx.tenant_id, kind="reel", mime="video/mp4",
                             original_name=f"corrected_{reel_ref.asset_id[:8]}.mp4", move=True)
        except Exception:  # noqa: BLE001
            return None  # correction failed; keep the original

    def _ensure_audio(self, ctx, video_path: str, voiceover_ref, music_ref=None) -> str:
        """Mux the voiceover (+ optional music bed) onto the rendered video if it has no audio."""
        from reelforge.data.media import probe_duration_ms

        has_audio = _probe_has_audio(video_path)
        vo_path = None
        if voiceover_ref:
            p = ctx.assets.get_local(voiceover_ref.asset_id, ctx.tenant_id)
            if (probe_duration_ms(p) or 0) > 200:
                vo_path = p
        if has_audio and (not music_ref or not vo_path):
            return video_path  # already has audio; no need to re-mux
        if not vo_path and not music_ref:
            return video_path  # no audio sources
        music_path = None
        if music_ref:
            mp = ctx.assets.get_local(getattr(music_ref, "asset_id", ""), ctx.tenant_id)
            if mp and (probe_duration_ms(mp) or 0) > 200:
                music_path = mp

        out = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False)
        out.close()
        try:
            if vo_path and music_path:
                subprocess.run(
                    ["ffmpeg", "-y", "-loglevel", "error",
                     "-i", video_path, "-i", vo_path, "-i", music_path,
                     "-filter_complex",
                     "[2:a]volume=0.15,aloop=loop=-1:size=2e9[m];"
                     "[1:a][m]amix=inputs=2:duration=first:dropout_transition=0,"
                     "loudnorm=I=-14:TP=-1:LRA=11[a]",
                     "-map", "0:v", "-map", "[a]",
                     "-c:v", "copy", "-c:a", "aac", "-b:a", "128k", "-shortest", out.name],
                    check=True, timeout=180)
            elif vo_path:
                subprocess.run(
                    ["ffmpeg", "-y", "-loglevel", "error",
                     "-i", video_path, "-i", vo_path,
                     "-filter_complex", "[1:a]loudnorm=I=-14:TP=-1:LRA=11[a]",
                     "-map", "0:v", "-map", "[a]",
                     "-c:v", "copy", "-c:a", "aac", "-b:a", "128k", "-shortest", out.name],
                    check=True, timeout=180)
            else:
                subprocess.run(
                    ["ffmpeg", "-y", "-loglevel", "error",
                     "-i", video_path, "-i", music_path,
                     "-filter_complex", "[1:a]volume=0.25,aloop=loop=-1:size=2e9[a]",
                     "-map", "0:v", "-map", "[a]",
                     "-c:v", "copy", "-c:a", "aac", "-b:a", "128k", "-t", "20", out.name],
                    check=True, timeout=180)
            return out.name
        except Exception:  # noqa: BLE001
            return video_path  # fall back to the video as-is

    def _concat_scenes(self, ctx: StepContext, scene_clips: list) -> str | None:
        """Concatenate scene clips with smooth crossfade transitions between them."""
        if not shutil.which("ffmpeg") or not scene_clips:
            return None
        tmpdir = tempfile.mkdtemp(prefix="rf_concat_")
        # Step 1: Normalize each clip to 1080x1920 24fps with audio preserved
        normalized = []
        for i, clip in enumerate(scene_clips):
            p = ctx.assets.get_local(clip.asset_id, ctx.tenant_id)
            out = os.path.join(tmpdir, f"norm_{i}.mp4")
            try:
                subprocess.run(
                    ["ffmpeg", "-y", "-loglevel", "error", "-i", str(p),
                     "-vf", f"scale={REEL_W}:{REEL_H}:force_original_aspect_ratio=increase,"
                            f"crop={REEL_W}:{REEL_H}",
                     "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "24",
                     "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
                     out],
                    check=True, timeout=120)
                normalized.append(out)
                log.info("concat.scene_normalized", index=i)
            except Exception as e:  # noqa: BLE001
                log.warning("concat.scene_failed", index=i, error=str(e))
                continue
        if len(normalized) < 2:
            return normalized[0] if normalized else None

        # Step 2: Concat with xfade transitions (0.5s crossfade between scenes)
        out_file = os.path.join(tmpdir, "final.mp4")
        try:
            if len(normalized) == 2:
                # 2 clips: one xfade
                subprocess.run(
                    ["ffmpeg", "-y", "-loglevel", "error",
                     "-i", normalized[0], "-i", normalized[1],
                     "-filter_complex",
                     "[0:v][1:v]xfade=transition=fade:duration=0.5[v];"
                     "[0:a][1:a]acrossfade=d=0.5[a]",
                     "-map", "[v]", "-map", "[a]",
                     "-c:v", "libx264", "-pix_fmt", "yuv420p",
                     "-c:a", "aac", "-b:a", "128k", out_file],
                    check=True, timeout=120)
            else:
                # 3+ clips: chain xfades with offset calculation
                # Build the filter_complex string for N-1 xfades
                probes = []
                for n in normalized:
                    try:
                        d = float(subprocess.check_output(
                            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
                             "-of", "csv=p=0", n], timeout=10).decode().strip())
                    except Exception:
                        d = 5.0
                    probes.append(d)

                # Build xfade chain: [0:v][1:v]xfade=...[v1]; [v1][2:v]xfade=...[v2]...
                vlabel = "[0:v]"
                alabel = "[0:a]"
                offset = 0
                fc_parts = []
                for i in range(1, len(normalized)):
                    offset += probes[i-1] - 0.5  # overlap by 0.5s
                    new_v = f"[v{i}]" if i < len(normalized)-1 else "[vout]"
                    new_a = f"[a{i}]" if i < len(normalized)-1 else "[aout]"
                    fc_parts.append(
                        f"{vlabel}[{i}:v]xfade=transition=fade:duration=0.5:offset={offset:.2f}{new_v}")
                    fc_parts.append(
                        f"{alabel}[{i}:a]acrossfade=d=0.5{new_a}")
                    vlabel = new_v
                    alabel = new_a

                inputs = []
                for n in normalized:
                    inputs += ["-i", n]

                subprocess.run(
                    ["ffmpeg", "-y", "-loglevel", "error", *inputs,
                     "-filter_complex", ";".join(fc_parts),
                     "-map", "[vout]", "-map", "[aout]",
                     "-c:v", "libx264", "-pix_fmt", "yuv420p",
                     "-c:a", "aac", "-b:a", "128k", out_file],
                    check=True, timeout=180)

            if os.path.exists(out_file) and os.path.getsize(out_file) > 1000:
                log.info("compose.concat_done", clips=len(normalized), transitions="xfade", out=out_file)
                return out_file
            return None
        except Exception as e:  # noqa: BLE001
            log.warning("concat.xfade_failed", error=str(e))
            # Fallback: plain concat without transitions
            list_file = os.path.join(tmpdir, "concat.txt")
            with open(list_file, "w") as f:
                f.write("\n".join(f"file '{n}'" for n in normalized))
            try:
                subprocess.run(
                    ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
                     "-i", list_file, "-c", "copy", out_file],
                    check=True, timeout=120)
                if os.path.exists(out_file) and os.path.getsize(out_file) > 1000:
                    log.info("compose.concat_done_fallback", clips=len(normalized), out=out_file)
                    return out_file
            except Exception:
                pass
            return None
            return None

    def _visual_base(self, ctx: StepContext, avatar_ref, duration_ms: int,
                     voiceover_ref=None, music_ref=None, scene_clips=None):
        """Build the visual base. If multiple scene clips: concat them. Else use avatar.
        Else synthesize a test-pattern. None if ffmpeg unavailable."""
        from reelforge.data.media import probe_duration_ms, probe_dimensions

        # Multi-scene: concatenate all Wan clips into one continuous video
        if scene_clips and len(scene_clips) > 1:
            concat_path = self._concat_scenes(ctx, scene_clips)
            if concat_path:
                return concat_path

        avatar_path = ctx.assets.get_local(avatar_ref.asset_id, ctx.tenant_id)
        avatar_dur = probe_duration_ms(avatar_path) or 0
        if avatar_dur > 500:  # real avatar video (G2+)
            return self._enhance_avatar(avatar_path, duration_ms)

        if not shutil.which("ffmpeg"):
            return None

        secs = max(3.0, duration_ms / 1000.0)
        video_tmp = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False)
        video_tmp.close()
        try:
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi",
                 "-i", f"testsrc=size={REEL_W}x{REEL_H}:rate={REEL_FPS}",
                 "-t", f"{secs:.1f}", "-pix_fmt", "yuv420p", video_tmp.name],
                check=True, timeout=180,
            )
        except Exception:  # noqa: BLE001
            return None

        # Mux voiceover audio (+ optional music bed ducked under VO) if real files.
        vo_path = None
        if voiceover_ref is not None:
            p = ctx.assets.get_local(voiceover_ref.asset_id, ctx.tenant_id)
            if (probe_duration_ms(p) or 0) > 200:
                vo_path = p
        music_path = None
        if music_ref is not None:
            mp = ctx.assets.get_local(getattr(music_ref, "asset_id", ""), ctx.tenant_id)
            if mp and (probe_duration_ms(mp) or 0) > 200:
                music_path = mp
        if vo_path is None and music_path is None:
            return video_tmp.name  # silent base

        muxed = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False)
        muxed.close()
        try:
            if vo_path and music_path:
                # VO + music ducked: music at 15% volume, looped, amix with VO (VO dominant)
                subprocess.run(
                    ["ffmpeg", "-y", "-loglevel", "error",
                     "-i", video_tmp.name, "-i", vo_path, "-i", music_path,
                     "-filter_complex",
                     "[2:a]volume=0.15,aloop=loop=-1:size=2e9[m];"
                     "[1:a][m]amix=inputs=2:duration=first:dropout_transition=0[a]",
                     "-map", "0:v", "-map", "[a]",
                     "-c:v", "libx264", "-pix_fmt", "yuv420p",
                     "-c:a", "aac", "-b:a", "128k", "-shortest", muxed.name],
                    check=True, timeout=180,
                )
            elif music_path:
                # Music only (no VO): gentle bed
                subprocess.run(
                    ["ffmpeg", "-y", "-loglevel", "error",
                     "-i", video_tmp.name, "-i", music_path,
                     "-filter_complex", "[1:a]volume=0.25,aloop=loop=-1:size=2e9[a]",
                     "-map", "0:v", "-map", "[a]",
                     "-c:v", "libx264", "-pix_fmt", "yuv420p",
                     "-c:a", "aac", "-b:a", "128k", "-t", f"{secs:.1f}", muxed.name],
                    check=True, timeout=180,
                )
            else:
                # VO only
                subprocess.run(
                    ["ffmpeg", "-y", "-loglevel", "error", "-i", video_tmp.name, "-i", vo_path,
                     "-c:v", "copy", "-c:a", "aac", "-b:a", "128k", "-shortest", muxed.name],
                    check=True, timeout=180,
                )
            return muxed.name
        except Exception:  # noqa: BLE001
            return video_tmp.name  # fall back to silent/simple base

    def _enhance_avatar(self, avatar_path: str, duration_ms: int) -> str:
        """Post-process the raw avatar: blurred background fill (Instagram Story look) +
        slow zoom (Ken Burns). Returns the enhanced video path."""
        secs = max(3.0, duration_ms / 1000.0)
        out = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False)
        out.close()
        try:
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error",
                 "-i", avatar_path,
                 "-filter_complex",
                 # Blurred background: scale to cover 1080x1920 + heavy blur
                 f"[0:v]scale={REEL_W}:{REEL_H}:force_original_aspect_ratio=increase,"
                 f"crop={REEL_W}:{REEL_H},gblur=sigma=30[bg];"
                 # Foreground: scale avatar to fit width, keep aspect
                 f"[0:v]scale={REEL_W}:-2[fg];"
                 # Composite: foreground centered on blurred background
                 f"[bg][fg]overlay=(W-w)/2:(H-h)/2,"
                 # Slow zoom: subtle Ken Burns (1.0 → 1.06 over the clip)
                 f"zoompan=z='min(zoom+0.0004,1.06)':d=1:s={REEL_W}x{REEL_H}:fps={REEL_FPS}",
                 "-c:v", "libx264", "-pix_fmt", "yuv420p", "-t", f"{secs:.1f}",
                 "-an",  # no audio (added later in composition)
                 out.name],
                check=True, timeout=180,
            )
            return out.name
        except Exception:  # noqa: BLE001
            return avatar_path  # fall back to raw avatar
