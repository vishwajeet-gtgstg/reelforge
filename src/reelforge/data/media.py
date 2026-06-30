"""Thin ffmpeg/ffprobe helpers (Phase 0 uses these only for metadata; real
transcoding arrives in Phase 4 reel composition). All calls are guarded so the
dry-run pipeline never hard-fails if ffmpeg is absent.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path


def have_ffprobe() -> bool:
    return shutil.which("ffprobe") is not None


def have_ffmpeg() -> bool:
    return shutil.which("ffmpeg") is not None


def probe_duration_ms(path: Path | str) -> int | None:
    if not have_ffprobe():
        return None
    try:
        out = subprocess.check_output(
            [
                "ffprobe", "-v", "error", "-show_entries", "format=duration",
                "-of", "json", str(path),
            ],
            stderr=subprocess.DEVNULL,
            timeout=30,
        )
        dur = float(json.loads(out)["format"]["duration"])
        return int(dur * 1000)
    except Exception:  # noqa: BLE001
        return None


def probe_dimensions(path: Path | str) -> tuple[int | None, int | None]:
    if not have_ffprobe():
        return None, None
    try:
        out = subprocess.check_output(
            [
                "ffprobe", "-v", "error", "-select_streams", "v:0",
                "-show_entries", "stream=width,height", "-of", "json", str(path),
            ],
            stderr=subprocess.DEVNULL,
            timeout=30,
        )
        s = json.loads(out)["streams"][0]
        return int(s.get("width") or 0) or None, int(s.get("height") or 0) or None
    except Exception:  # noqa: BLE001
        return None, None
