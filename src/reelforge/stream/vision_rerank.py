"""Vision re-rank — markerless picking for mute streams.

After energy/lexicon picking proposes candidates, pull ONE frame at each
candidate's midpoint from the source video and ask GLM-4.6V-Flash (free) how
visually interesting it is (0-10). Keeps the best `keep` candidates.
Falls back to original order on any failure — never blocks the pipeline.
"""

from __future__ import annotations

import re
import subprocess
import tempfile
import time
from pathlib import Path

import httpx

from reelforge.core.logging import get_logger

log = get_logger("reelforge.stream.vision_rerank")

_url_cache: dict = {"url": "", "ts": 0.0}


def _direct_url(video_url: str) -> str:
    now = time.time()
    if _url_cache["url"] and now - _url_cache["ts"] < 900:
        return _url_cache["url"]
    p = subprocess.run(["yt-dlp", "-g", "--no-update", video_url],
                       capture_output=True, text=True, timeout=90)
    urls = (p.stdout or "").strip().splitlines()
    if p.returncode != 0 or not urls:
        raise RuntimeError(f"yt-dlp -g failed: {p.stderr[-200:]}")
    _url_cache.update(url=urls[-1], ts=now)  # merged mp4 when available
    return urls[-1]


def _frame_at(video_url: str, t_s: float) -> Path | None:
    try:
        url = _direct_url(video_url)
        out = Path(tempfile.mkstemp(suffix=".jpg")[1])
        p = subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{max(0.0, t_s):.1f}",
             "-i", url, "-frames:v", "1", "-q:v", "4", str(out)],
            capture_output=True, timeout=60,
        )
        if p.returncode == 0 and out.exists() and out.stat().st_size > 5000:
            return out
    except Exception as e:  # noqa: BLE001
        log.warning("vision_rerank.frame_failed", error=str(e)[:120])
    return None


def _score_frame(frame: Path, key: str) -> float:
    import base64

    b64 = base64.b64encode(frame.read_bytes()).decode()
    r = httpx.post(
        "https://api.z.ai/api/anthropic/v1/messages",
        headers={"x-api-key": key, "anthropic-version": "2023-06-01",
                 "content-type": "application/json"},
        json={"model": "glm-4.6v-flash", "max_tokens": 1600, "messages": [{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": b64}},
            {"type": "text", "text": "Rate this GTA 6 gameplay frame 0-10 for how visually "
                                     "interesting/action-packed it is for a short clip (explosions, "
                                     "chases, stunts, crashes = high; empty street/menu/idle = low). "
                                     "Output ONLY the number."}]}]},
        timeout=90,
    )
    text = "".join(b.get("text", "") for b in r.json().get("content", []) if b.get("type") == "text")
    m = re.findall(r"\d+(?:\.\d+)?", text)
    return min(10.0, max(0.0, float(m[-1]))) if m else 5.0


def rerank(video_url: str, clips: list, keep: int) -> list:
    """clips: HighlightClip list — returns best `keep` (same objects, updated score)."""
    if len(clips) <= keep:
        return clips
    from reelforge.stream.teleprompter import _zai_key

    key = _zai_key()
    if not key:
        return clips[:keep]
    try:
        for c in clips:
            mid_s = (c.start_ms + c.end_ms) / 2 / 1000
            frame = _frame_at(video_url, mid_s)
            if frame:
                v = _score_frame(frame, key)
                c.why.append(f"vision {v:.0f}/10")
                c.score = round(0.5 * c.score + 0.5 * (v / 10.0), 4)
                frame.unlink(missing_ok=True)
        clips.sort(key=lambda c: (-c.score, c.start_ms))
        log.info("vision_rerank.done", scores=[round(c.score, 2) for c in clips])
    except Exception as e:  # noqa: BLE001
        log.warning("vision_rerank.failed", error=str(e)[:120])
    return clips[:keep]
