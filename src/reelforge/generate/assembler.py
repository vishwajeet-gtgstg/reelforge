"""Timeline assembler: stitches SceneClips into one final reel.

ALL ffmpeg for assembly lives HERE (concat, transitions, captions, music, loudness).
The orchestrator and generation_composition never touch ffmpeg directly.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile

from reelforge.core.logging import get_logger
from reelforge.core.types import AssetRef, ReelManifest, SceneClip, Script

log = get_logger("reelforge.generate.assembler")

REEL_W, REEL_H, REEL_FPS = 1080, 1920, 24
XFADE_DURATION = 0.5  # seconds


class TimelineAssembler:
    """Assembles scene clips into a final 9:16 reel with transitions + captions."""

    def assemble(self, ctx, scene_clips: list[SceneClip],
                 captions: list, script: Script,
                 music_ref=None) -> tuple[AssetRef, ReelManifest]:
        """Returns (reel AssetRef, ReelManifest)."""
        from reelforge.render import measure_lufs, render_reel

        # Step 1: Concatenate scene clips with crossfade transitions
        concatenated = self._concat_with_xfade(ctx, scene_clips)
        if not concatenated:
            raise RuntimeError("Failed to concatenate scene clips")

        # Step 2: Build the reel manifest for caption overlay
        dur = int(sum(c.duration_s for c in scene_clips) * 1000)
        manifest = ReelManifest(
            source_job_id=ctx.job_id, sha256="pending", duration_ms=dur, fps=REEL_FPS,
            width=REEL_W, height=REEL_H, lufs=-14.0, captions=captions,
            hook={"text": script.hook, "ms_range": [0, min(2500, dur)], "kind": "question"},
            cta={"text": script.cta, "ms_range": [max(0, dur - 2500), dur], "link_in_bio": False},
            reframes=[{"ms_range": [0, dur], "crop_x": 0.5, "crop_y": 0.45, "scale": 1.0}],
            language=script.language,
            visual_effects={"progress_bar": True},
        )

        # Step 3: Render captions onto the concatenated video
        tmp = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False)
        tmp.close()
        render_reel(
            source=concatenated, clip_start_ms=0, clip_end_ms=dur,
            manifest=manifest.model_dump(mode="json"),
            reframe={"crop_x": 0.5, "crop_y": 0.45, "scale": 1.0}, out_path=tmp.name,
        )
        reel_ref = ctx.assets.put(
            tmp.name, tenant_id=ctx.tenant_id, kind="reel", mime="video/mp4",
            original_name=f"{manifest.reel_id}.mp4", duration_ms=dur,
            width=REEL_W, height=REEL_H, move=True,
        )
        manifest.sha256 = reel_ref.asset_id
        manifest.lufs = measure_lufs(ctx.assets.get_local(reel_ref.asset_id, ctx.tenant_id))

        log.info("assemble.done", reel=reel_ref.asset_id[:12], dur_ms=dur,
                 scenes=len(scene_clips))
        return reel_ref, manifest

    def _concat_with_xfade(self, ctx, scene_clips: list[SceneClip]) -> str | None:
        """Concatenate clips with xfade transitions. Returns the output path or None."""
        if not shutil.which("ffmpeg") or not scene_clips:
            return None
        tmpdir = tempfile.mkdtemp(prefix="rf_assemble_")

        # Step 1: Normalize each clip
        normalized = []
        for i, clip in enumerate(scene_clips):
            p = ctx.assets.get_local(clip.video_ref["asset_id"], ctx.tenant_id)
            out = os.path.join(tmpdir, f"norm_{i}.mp4")
            try:
                subprocess.run(
                    ["ffmpeg", "-y", "-loglevel", "error", "-i", str(p),
                     "-vf", f"scale={REEL_W}:{REEL_H}:force_original_aspect_ratio=increase,"
                            f"crop={REEL_W}:{REEL_H}",
                     "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", str(REEL_FPS),
                     "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
                     out],
                    check=True, timeout=120)
                normalized.append(out)
            except Exception as e:  # noqa: BLE001
                log.warning("assemble.normalize_failed", index=i, error=str(e))
                continue

        if len(normalized) == 1:
            return normalized[0]
        if not normalized:
            return None

        # Step 2: Probe durations for xfade offset calculation
        durations = []
        for n in normalized:
            try:
                d = float(subprocess.check_output(
                    ["ffprobe", "-v", "error", "-show_entries", "format=duration",
                     "-of", "csv=p=0", n], timeout=10).decode().strip())
            except Exception:
                d = 5.0
            durations.append(d)

        # Step 3: Build xfade chain
        out_file = os.path.join(tmpdir, "final.mp4")
        try:
            if len(normalized) == 2:
                subprocess.run(
                    ["ffmpeg", "-y", "-loglevel", "error",
                     "-i", normalized[0], "-i", normalized[1],
                     "-filter_complex",
                     f"[0:v][1:v]xfade=transition=fade:duration={XFADE_DURATION}[v];"
                     f"[0:a][1:a]acrossfade=d={XFADE_DURATION}[a]",
                     "-map", "[v]", "-map", "[a]",
                     "-c:v", "libx264", "-pix_fmt", "yuv420p",
                     "-c:a", "aac", "-b:a", "128k", out_file],
                    check=True, timeout=180)
            else:
                vlabel, alabel = "[0:v]", "[0:a]"
                offset = 0
                parts = []
                for i in range(1, len(normalized)):
                    offset += durations[i - 1] - XFADE_DURATION
                    nv = f"[v{i}]" if i < len(normalized) - 1 else "[vout]"
                    na = f"[a{i}]" if i < len(normalized) - 1 else "[aout]"
                    parts.append(
                        f"{vlabel}[{i}:v]xfade=transition=fade:duration={XFADE_DURATION}:offset={offset:.2f}{nv}")
                    parts.append(
                        f"{alabel}[{i}:a]acrossfade=d={XFADE_DURATION}{na}")
                    vlabel, alabel = nv, na

                inputs = []
                for n in normalized:
                    inputs += ["-i", n]
                subprocess.run(
                    ["ffmpeg", "-y", "-loglevel", "error", *inputs,
                     "-filter_complex", ";".join(parts),
                     "-map", "[vout]", "-map", "[aout]",
                     "-c:v", "libx264", "-pix_fmt", "yuv420p",
                     "-c:a", "aac", "-b:a", "128k", out_file],
                    check=True, timeout=300)

            if os.path.exists(out_file) and os.path.getsize(out_file) > 1000:
                log.info("assemble.concat_done", clips=len(normalized), transitions="xfade")
                return out_file
            return None
        except Exception as e:  # noqa: BLE001
            log.warning("assemble.xfade_failed", error=str(e), fallback="plain_concat")
            # Fallback: plain concat
            list_file = os.path.join(tmpdir, "concat.txt")
            with open(list_file, "w") as f:
                f.write("\n".join(f"file '{n}'" for n in normalized))
            try:
                subprocess.run(
                    ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
                     "-i", list_file, "-c", "copy", out_file],
                    check=True, timeout=120)
                return out_file if os.path.exists(out_file) else None
            except Exception:
                return None
