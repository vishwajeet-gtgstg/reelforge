"""yt-dlp VOD front door: list channel videos, download (optionally a section), extract audio.

Kept dependency-free: shells out to the system `yt-dlp` + `ffmpeg`. Ledgers under
data/stream/ make re-runs idempotent (downloads.jsonl / vods.jsonl).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

from reelforge.core.logging import get_logger

log = get_logger("reelforge.stream.vod")

_REPO = Path(__file__).resolve().parents[3]
STREAM_DIR = _REPO / "data/stream"
DOWNLOAD_LEDGER = STREAM_DIR / "downloads.jsonl"
VOD_LEDGER = STREAM_DIR / "vods.jsonl"


def _ensure_dirs() -> None:
    STREAM_DIR.mkdir(parents=True, exist_ok=True)


def _run(cmd: list[str], timeout: int = 3600) -> subprocess.CompletedProcess:
    log.info("vod.cmd", cmd=" ".join(cmd[:8]) + (" ..." if len(cmd) > 8 else ""))
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def _ytdlp_bin() -> str:
    """Prefer a fresh system binary — a stale yt-dlp in some venv shadows PATH inside `uv run`."""
    for cand in (os.environ.get("YT_DLP_BIN"), "/opt/homebrew/bin/yt-dlp", "/usr/local/bin/yt-dlp"):
        if cand and Path(cand).exists():
            return cand
    w = shutil.which("yt-dlp")
    if not w:
        raise RuntimeError("yt-dlp not found — brew install yt-dlp")
    return w


def _normalize_channel(channel: str) -> str:
    c = channel.strip().rstrip("/")
    if c.startswith("http"):
        return c if not c.endswith(("videos", "streams", "featured")) else c.rsplit("/", 1)[0]
    if c.startswith("@"):
        return f"https://www.youtube.com/{c}"
    if c.startswith("UC"):
        return f"https://www.youtube.com/channel/{c}"
    return f"https://www.youtube.com/@{c}"


def list_vods(channel: str, limit: int = 15) -> list[dict]:
    """Latest uploads of a channel (finished streams included; live excluded).

    Returns [{id, title, duration_s, is_live, url}] newest-first.
    """
    if shutil.which("yt-dlp") is None:
        raise RuntimeError("yt-dlp not found on PATH — brew install yt-dlp")
    url = _normalize_channel(channel) + "/videos"
    p = _run([_ytdlp_bin(), "--no-update", "-J", "--flat-playlist",
              "--playlist-items", f"1:{limit}", url], timeout=300)
    if p.returncode != 0:
        raise RuntimeError(f"yt-dlp list failed: {p.stderr[-400:]}")
    data = json.loads(p.stdout)
    entries = data.get("entries") or []
    out: list[dict] = []
    for e in entries:
        if not e or not e.get("id"):
            continue
        live_status = e.get("live_status") or ("is_live" if e.get("is_live") else "")
        out.append({
            "id": e["id"],
            "title": (e.get("title") or "")[:140],
            "duration_s": int(e["duration"]) if e.get("duration") else None,
            "is_live": live_status == "is_live",
            "url": f"https://www.youtube.com/watch?v={e['id']}",
        })
    log.info("vod.listed", channel=channel, n=len(out))
    return out


def _ledger_has(key: str) -> Path | None:
    if not DOWNLOAD_LEDGER.exists():
        return None
    for ln in DOWNLOAD_LEDGER.read_text(errors="replace").splitlines():
        try:
            row = json.loads(ln)
        except Exception:  # noqa: BLE001
            continue
        if row.get("key") == key and row.get("path") and Path(row["path"]).exists():
            return Path(row["path"])
    return None


def download_video(video: str, dest_dir: Path, *, start_s: int | None = None,
                   end_s: int | None = None, max_height: int = 1080) -> Path:
    """Download a video (optionally only [start_s, end_s]) as mp4. Idempotent per (id, section)."""
    if shutil.which("yt-dlp") is None:
        raise RuntimeError("yt-dlp not found on PATH — brew install yt-dlp")
    dest_dir.mkdir(parents=True, exist_ok=True)
    key = f"{video}:{start_s if start_s is not None else 'full'}:{end_s if end_s is not None else ''}"
    cached = _ledger_has(key)
    if cached:
        log.info("vod.download_cached", key=key)
        return cached

    cmd = [
        _ytdlp_bin(), "--no-update",
        # sort-mode selection: works on live (HLS, mp4-only audio) AND archived VODs
        "-f", "bv*+ba/b", "-S", f"res:{max_height},ext:mp4:m4a",
        "--merge-output-format", "mp4",
        "--no-playlist", "--retries", "3", "--socket-timeout", "20",
        # per-SECTION filename: same video id appears once per clip in audio-first
        # mode, and identical names would make yt-dlp reuse the first section's file
        "-o", str(dest_dir / (f"%(id)s_s{start_s}-{end_s}.%(ext)s" if start_s is not None
                              else "%(id)s.%(ext)s")),
        "--print", "after_move:filepath",
        video,
    ]
    if start_s is not None:
        # keyframe-snapped section (no re-encode) — highlight timings are internal
        # to the downloaded file, so absolute drift is irrelevant here.
        section = f"*{start_s}-{end_s if end_s is not None else ''}"
        cmd[2:2] = ["--download-sections", section]

    p = _run(cmd, timeout=7200)
    paths = [ln.strip() for ln in (p.stdout or "").splitlines() if ln.strip().endswith((".mp4", ".mkv", ".webm"))]
    if p.returncode != 0 or not paths:
        raise RuntimeError(f"yt-dlp download failed (rc={p.returncode}): {(p.stderr or p.stdout)[-500:]}")
    path = Path(paths[-1])
    _ensure_dirs()
    with DOWNLOAD_LEDGER.open("a") as f:
        f.write(json.dumps({"key": key, "path": str(path), "ts": datetime.now(timezone.utc).isoformat()}) + "\n")
    log.info("vod.downloaded", path=str(path), mb=round(path.stat().st_size / 1e6, 1))
    return path


def download_audio(video: str, dest_dir: Path, *, start_s: int | None = None,
                   end_s: int | None = None) -> Path:
    """Audio-only pull (~1/20 the bytes of video) — audio-first mode for long VODs
    on throttled links; optional [start_s, end_s] section (live-DVR windows).
    Idempotent per (video, section)."""
    if shutil.which("yt-dlp") is None:
        raise RuntimeError("yt-dlp not found on PATH — brew install yt-dlp")
    dest_dir.mkdir(parents=True, exist_ok=True)
    key = f"audio:{video}:{start_s if start_s is not None else 'full'}:{end_s if end_s is not None else ''}"
    cached = _ledger_has(key)
    if cached:
        log.info("vod.download_cached", key=key)
        return cached
    cmd = [
        _ytdlp_bin(), "--no-update",
        "-f", "ba[abr<=70]/ba[ext=m4a]/ba/b", "-x", "--audio-format", "mp3", "--audio-quality", "32K",
        "--no-playlist", "--retries", "3", "--socket-timeout", "20",
        "-o", str(dest_dir / (f"%(id)s_a{start_s}-{end_s}.%(ext)s" if start_s is not None
                              else "%(id)s.%(ext)s")),
        "--print", "after_move:filepath",
    ]
    if start_s is not None:
        cmd += ["--download-sections", f"*{start_s}-{end_s if end_s is not None else ''}"]
    cmd.append(video)
    p = _run(cmd, timeout=7200)
    paths = [ln.strip() for ln in (p.stdout or "").splitlines()
             if ln.strip().endswith((".mp3", ".m4a", ".opus", ".ogg", ".webm"))]
    if p.returncode != 0 or not paths:
        raise RuntimeError(f"yt-dlp audio download failed (rc={p.returncode}): {(p.stderr or p.stdout)[-500:]}")
    path = Path(paths[-1])
    _ensure_dirs()
    with DOWNLOAD_LEDGER.open("a") as f:
        f.write(json.dumps({"key": key, "path": str(path), "ts": datetime.now(timezone.utc).isoformat()}) + "\n")
    log.info("vod.audio_downloaded", path=str(path), mb=round(path.stat().st_size / 1e6, 1))
    return path


def extract_audio(video: Path, out: Path) -> Path:
    """16 kHz mono mp3 — the ASR/energy working format."""
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists() and out.stat().st_size > 1024:
        return out
    p = _run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(video),
              "-vn", "-ac", "1", "-ar", "16000", "-b:a", "32k", str(out)], timeout=1800)
    if p.returncode != 0 or not out.exists():
        raise RuntimeError(f"ffmpeg audio extract failed: {p.stderr[-300:]}")
    return out


def _read_vod_rows() -> list[dict]:
    if not VOD_LEDGER.exists():
        return []
    rows = []
    for ln in VOD_LEDGER.read_text(errors="replace").splitlines():
        try:
            rows.append(json.loads(ln))
        except Exception:  # noqa: BLE001
            continue
    return rows


def already_processed(vod_id: str) -> bool:
    return any(r.get("vod_id") == vod_id and r.get("status") in ("rendered", "published")
               for r in _read_vod_rows())


def mark_processed(vod_id: str, status: str) -> None:
    _ensure_dirs()
    with VOD_LEDGER.open("a") as f:
        f.write(json.dumps({"vod_id": vod_id, "status": status,
                            "ts": datetime.now(timezone.utc).isoformat()}) + "\n")
