"""BGM under clips — ducked royalty-free music (MoneyPrinterTurbo's free library).

Mixed at low volume under the game+voice audio, faded in/out, loudness-limited,
video stream copied untouched. Env: REELFORGE__STREAM__BGM=0 to disable.
"""

from __future__ import annotations

import os
import random
import subprocess
from pathlib import Path

from reelforge.core.logging import get_logger

log = get_logger("reelforge.stream.bgm")

BGM_LIB = Path.home() / "apps/MoneyPrinterTurbo/resource/songs"


def bgm_enabled() -> bool:
    return (os.environ.get("REELFORGE__STREAM__BGM", "1").strip().lower()
            not in ("0", "false", "off") and BGM_LIB.exists()
            and any(BGM_LIB.glob("*.mp3")))


def pick_bgm(seed: int | None = None) -> Path | None:
    tracks = sorted(BGM_LIB.glob("*.mp3"))
    if not tracks:
        return None
    rng = random.Random(seed if seed is not None else random.random())
    return rng.choice(tracks)


def _dur(path: Path) -> float:
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", str(path)], stderr=subprocess.DEVNULL, timeout=30)
    return float(out.strip())


def mix_bgm(reel_path: Path | str, out_path: Path | str, bgm_path: Path | str,
            duck_db: float = -21.0, fade_s: float = 1.2) -> Path:
    reel, out, bgm = Path(reel_path), Path(out_path), Path(bgm_path)
    dur = _dur(reel)
    fade_out_start = max(0.0, dur - fade_s)
    fc = (
        f"[1:a]volume={duck_db}dB,"
        f"afade=t=in:st=0:d={fade_s},"
        f"afade=t=out:st={fade_out_start:.2f}:d={fade_s}[bg];"
        f"[0:a][bg]amix=inputs=2:duration=first:normalize=0,"
        f"alimiter=limit=0.95[a]"
    )
    p = subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error",
         "-i", str(reel), "-stream_loop", "-1", "-i", str(bgm),
         "-filter_complex", fc,
         "-map", "0:v", "-map", "[a]",
         "-c:v", "copy", "-c:a", "aac", "-b:a", "160k",
         "-movflags", "+faststart", str(out)],
        capture_output=True, text=True, timeout=600,
    )
    if p.returncode != 0 or not out.exists():
        raise RuntimeError(f"bgm mix failed: {p.stderr[-300:]}")
    log.info("bgm.mixed", out=out.name, track=bgm.name, duck_db=duck_db)
    return out
