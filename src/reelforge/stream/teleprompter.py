"""Teleprompter — watches the live stream, tells the (mute-ish) streamer WHAT to say.

Every few minutes (or on viewer chat): grab a frame from the LIVE stream →
GLM-4.6V-Flash (FREE vision on z.ai) reads the scene → writes ONE Hinglish line
the streamer should say → Telegram. Fallback: rotating canned lines.
"""

from __future__ import annotations

import base64
import os
import subprocess
import tempfile
import time
from pathlib import Path

import httpx

from reelforge.core.logging import get_logger

log = get_logger("reelforge.stream.teleprompter")

_ZAI_URL = "https://api.z.ai/api/anthropic/v1/messages"
_FALLBACKS = [
    "Yo chat — agar ye mission pass ho gaya to main legend ho gaya 🔥",
    "Drop a 🔥 in chat if you're watching this live!",
    "Ye game ka physics dekh ke pagal ho jao ge — follow karlo, clips aayenge daily",
    "Agar aap GTA 6 nahi khele to kya kha rahe ho life me? Comment karo",
    "Next mission me chaos karenge — stick around!",
    "Share this with one friend who's still sleeping on GTA 6",
    "Chat bolo — aage police chase karun ya stunt?",
    "Ye moment kal ka Short banega — follow so you don't miss it 🎬",
]


def _zai_key() -> str:
    env = os.environ.get("ZAI_KEY") or os.environ.get("GLM_API_KEY")
    if env:
        return env.strip()
    kf = Path.home() / ".claude/.zai_key"
    if kf.exists():
        return kf.read_text().strip().splitlines()[0].strip()
    return ""


def fallback_line(seed: int = 0) -> str:
    return _FALLBACKS[int(time.time() // 60 + seed) % len(_FALLBACKS)]


_stream_url_cache: dict = {"url": "", "ts": 0.0}


def _stream_url(video_url: str) -> str:
    now = time.time()
    if _stream_url_cache["url"] and now - _stream_url_cache["ts"] < 600:
        return _stream_url_cache["url"]
    p = subprocess.run(["yt-dlp", "-g", "--no-update", video_url],
                       capture_output=True, text=True, timeout=60)
    url = (p.stdout or "").strip().splitlines()
    if p.returncode != 0 or not url:
        raise RuntimeError(f"yt-dlp -g failed: {p.stderr[-200:]}")
    _stream_url_cache.update(url=url[0], ts=now)
    return url[0]


def grab_frame(video_url: str) -> Path | None:
    try:
        hls = _stream_url(video_url)
        out = Path(tempfile.mkstemp(suffix=".jpg")[1])
        p = subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", hls,
             "-frames:v", "1", "-q:v", "4", str(out)],
            capture_output=True, timeout=45,
        )
        if p.returncode == 0 and out.exists() and out.stat().st_size > 5000:
            return out
    except Exception as e:  # noqa: BLE001
        log.warning("teleprompter.frame_failed", error=str(e)[:120])
    return None


def vision_line(frame: Path | None, extra_context: str = "") -> tuple[str, str]:
    """(line_to_say, scene_description). Falls back to canned lines on any failure."""
    key = _zai_key()
    if frame and key:
        try:
            b64 = base64.b64encode(frame.read_bytes()).decode()
            r = httpx.post(
                _ZAI_URL,
                headers={"x-api-key": key, "anthropic-version": "2023-06-01",
                         "content-type": "application/json"},
                json={
                    "model": "glm-4.6v-flash",
                    "max_tokens": 2500,  # it's a thinking model — needs room before the text block
                    "messages": [{
                        "role": "user",
                        "content": [
                            {"type": "image", "source": {
                                "type": "base64", "media_type": "image/jpeg", "data": b64}},
                            {"type": "text", "text":
                                "This is a frame from a live GTA 6 stream (PS5). "
                                "1) One short line: what's happening on screen. "
                                "2) Then write ONE natural line the streamer should SAY out loud "
                                "right now — Hinglish (Hindi+English mix, casual gamer tone), "
                                "hook/CTA/reaction depending on the scene. "
                                "Format exactly:\nSCENE: <scene>\nSAY: <line>"},
                        ],
                    }],
                },
                timeout=60,
            )
            if r.status_code == 200:
                text = "".join(b.get("text", "") for b in r.json().get("content", [])
                               if b.get("type") == "text")
                scene, say = "", ""
                for ln in text.splitlines():
                    if ln.upper().startswith("SCENE:"):
                        scene = ln.split(":", 1)[1].strip()
                    elif ln.upper().startswith("SAY:"):
                        say = ln.split(":", 1)[1].strip()
                if say:
                    return say[:200], scene[:120]
                log.warning("teleprompter.vision_unparsed", raw=text[:150])
        except Exception as e:  # noqa: BLE001
            log.warning("teleprompter.vision_failed", error=str(e)[:120])
    return fallback_line(), "fallback"
