"""Audio muxer: muxes a voiceover onto a video clip with proper duration handling.

ALL ffmpeg for audio muxing lives HERE — not in the orchestrator. Handles:
  - VO longer than video → extend video by freezing last frame (tpad=stop_mode=clone)
  - VO shorter than video → pad audio with silence (apad)
  - Loudness normalization to -14 LUFS
"""

from __future__ import annotations

import os
import subprocess
import tempfile

from reelforge.core.logging import get_logger

log = get_logger("reelforge.generate.audio_muxer")

LUFS_TARGET = "loudnorm=I=-14:TP=-1:LRA=11"


def _probe_duration(path: str) -> float:
    try:
        return float(subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "csv=p=0", path], timeout=10).decode().strip())
    except Exception:  # noqa: BLE001
        return 0.0


def mux_audio(video_path: str, vo_path: str) -> str:
    """Mux VO onto video. Returns the output path. Handles duration mismatch."""
    v_dur = _probe_duration(video_path)
    a_dur = _probe_duration(vo_path)
    out = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False)
    out.close()

    try:
        if a_dur > v_dur and v_dur > 0.5:
            # VO longer → freeze last frame to extend video
            extra = a_dur - v_dur + 0.3
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error",
                 "-i", video_path, "-i", vo_path,
                 "-filter_complex",
                 f"[0:v]tpad=stop_mode=clone:stop_duration={extra}[vpad];"
                 f"[1:a]{LUFS_TARGET}[a]",
                 "-map", "[vpad]", "-map", "[a]",
                 "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "24",
                 "-c:a", "aac", "-b:a", "128k", "-shortest", out.name],
                check=True, timeout=120)
        else:
            # VO shorter or equal → pad audio with silence
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error",
                 "-i", video_path, "-i", vo_path,
                 "-filter_complex", f"[1:a]apad,{LUFS_TARGET}[a]",
                 "-map", "0:v", "-map", "[a]",
                 "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "24",
                 "-c:a", "aac", "-b:a", "128k", "-shortest", out.name],
                check=True, timeout=120)
        log.info("audio_mux.done", v_dur=round(v_dur, 1), a_dur=round(a_dur, 1), out=out.name)
        return out.name
    except Exception as e:  # noqa: BLE001
        log.warning("audio_mux.failed", error=str(e))
        os.unlink(out.name)
        return video_path  # fallback: original video (no audio muxed)
