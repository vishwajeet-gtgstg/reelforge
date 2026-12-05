#!/usr/bin/env python3
"""stream_live_clipper.py — post Shorts WHILE the stream is still live.

Every --interval seconds: take the last --window seconds of the live stream
(minus --tail safety so the DVR has caught up), run the proven driver on that
section in its own run dir (1 clip, captions v2, BGM, auto-publish PUBLIC),
record the posted range so the post-storm never duplicates it, and enforce a
per-day upload cap (YouTube API quota: 1600 units per upload, ~10k/day default
→ ~5 uploads/day ceiling).

If the stream ends while this is running, it triggers the post-storm itself
(3 more clips) with retries — belt-and-braces alongside live_watch's autorun;
the driver lock + VOD ledger make double-runs harmless.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

os.environ.setdefault("REELFORGE_PROFILE", "local")
_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_ROOT / "src"))

from reelforge.core.logging import get_logger  # noqa: E402

log = get_logger("reelforge.stream.liveclip")

LAST_LIVE = _ROOT / "data/stream/last_live.json"
RUNS = _ROOT / "data/stream/runs"
QUOTA_FILE = _ROOT / "data/stream/upload_quota.json"


def _env() -> dict:
    e = {**os.environ, "REELFORGE__STREAM__PRIVACY": "public"}
    p = _ROOT / ".env"
    if p.exists():
        for line in p.read_text(errors="replace").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                e.setdefault(k, v)
    return e


def _day() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _uploads_today() -> int:
    if not QUOTA_FILE.exists():
        return 0
    try:
        rows = [json.loads(l) for l in QUOTA_FILE.read_text().splitlines() if l.strip()]
    except Exception:  # noqa: BLE001
        return 99  # unreadable ledger → assume spent (safe side)
    return sum(1 for r in rows if r.get("day") == _day())


def _count_upload() -> None:
    QUOTA_FILE.parent.mkdir(parents=True, exist_ok=True)
    with QUOTA_FILE.open("a") as f:
        f.write(json.dumps({"day": _day(), "ts": datetime.now(timezone.utc).isoformat()}) + "\n")


def _still_live(video_id: str) -> bool:
    try:
        p = subprocess.run(["/opt/homebrew/bin/yt-dlp", "--no-update", "-J",
                            f"https://www.youtube.com/watch?v={video_id}"],
                           capture_output=True, text=True, timeout=120)
        return p.returncode == 0 and json.loads(p.stdout).get("live_status") == "is_live"
    except Exception:  # noqa: BLE001
        return True  # don't abort the flood on a flaky check


def _read_ranges(vid: str) -> list[dict]:
    p = RUNS / vid / "posted_ranges.json"
    if not p.exists():
        return []
    try:
        return json.loads(p.read_text())
    except Exception:  # noqa: BLE001
        return []


def _run_driver(env: dict, vid: str, section: tuple[int, int] | None, subdir: str | None,
                max_clips: int, extra: list[str] = ()) -> int:
    cmd = ["uv", "run", "python", "scripts/stream_reels.py", "--video", vid,
           "--max-clips", str(max_clips), "--render", "--auto-approve", "--publish", *extra]
    if section:
        cmd += ["--section", f"{section[0]}-{section[1]}"]
    if subdir:
        cmd += ["--run-subdir", subdir]
    log.info("clipper.driver", section=section, subdir=subdir)
    with open(_ROOT / "data/stream/live_clipper.log", "a") as lf:
        return subprocess.run(cmd, cwd=str(_ROOT), env=env, stdout=lf,
                              stderr=subprocess.STDOUT, timeout=2400).returncode


def _ledger_window(vid: str, win_start: int, row: dict) -> None:
    ranges = _read_ranges(vid)
    ranges.append({"start_ms": win_start * 1000 + row["start_ms"],
                   "end_ms": win_start * 1000 + row["end_ms"],
                   "short": row.get("yt_video_id", ""), "subdir": row.get("_subdir", "")})
    p = RUNS / vid / "posted_ranges.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(ranges, indent=1))


def _post_storm(env: dict, vid: str) -> None:
    """Stream over → 3 more clips from the full VOD (retries past lock/VOD-lag)."""
    for i in range(6):
        time.sleep(90)
        rc = _run_driver(env, vid, None, None, 3, ["--vod-seo"])
        if rc == 0:
            log.info("clipper.post_storm_done", video=vid)
            _telegram(env, f"🎬 post-storm done: 3 more Shorts from {vid}")
            return
        log.warning("clipper.post_storm_retry", n=i + 1, rc=rc)
    _telegram(env, "⚠️ post-storm gave up after 6 tries — run stream_reels manually")


def _telegram(env: dict, text: str) -> None:
    tok, chat = env.get("TELEGRAM_BOT_TOKEN", ""), env.get("TELEGRAM_CHAT_ID", "")
    if not (tok and chat):
        return
    try:
        import httpx

        httpx.post(f"https://api.telegram.org/bot{tok}/sendMessage",
                   json={"chat_id": chat, "text": text[:3900]}, timeout=15)
    except Exception:  # noqa: BLE001
        pass


def main() -> int:
    ap = argparse.ArgumentParser(description="mid-stream Short poster (flood mode)")
    ap.add_argument("--interval", type=int, default=1200, help="seconds between windows")
    ap.add_argument("--window", type=int, default=900, help="seconds of stream per window")
    ap.add_argument("--tail", type=int, default=180, help="safety: skip the newest N seconds")
    ap.add_argument("--max-posts", type=int, default=2, help="upload cap for THIS invocation")
    ap.add_argument("--daily-cap", type=int, default=5, help="total uploads/day (API quota)")
    a = ap.parse_args()

    env = _env()
    posted = 0
    log.info("clipper.start", interval=a.interval, window=a.window, max_posts=a.max_posts)
    _telegram(env, "🌊 flood mode ON: posting a Short from your LIVE stream every ~20 min")

    while True:
        try:
            if not LAST_LIVE.exists():
                time.sleep(60)
                continue
            info = json.loads(LAST_LIVE.read_text())
            vid, start = info.get("video_id"), info.get("actual_start")
            if not vid or not start:
                time.sleep(60)
                continue

            if not _still_live(vid):
                log.info("clipper.stream_over", video=vid)
                _post_storm(env, vid)  # 3 more; harmless if live_watch's autorun beat us
                return 0

            elapsed = (datetime.now(timezone.utc) - datetime.fromisoformat(start)).total_seconds()
            win_end = int(elapsed) - a.tail
            if win_end < a.window + 60:  # stream too young for a full window
                time.sleep(120)
                continue
            win_start = max(0, win_end - a.window)

            # slide forward past anything already posted (no overlap, no gaps)
            last_end = max((r["end_ms"] for r in _read_ranges(vid)), default=0)
            if win_start * 1000 < last_end + 60_000:
                win_start = int(last_end / 1000) + 60
            if win_end - win_start < 180:  # nothing fresh enough yet
                time.sleep(a.interval)
                continue

            if posted >= a.max_posts or _uploads_today() >= a.daily_cap:
                log.info("clipper.cap_reached", posted=posted,
                         uploads_today=_uploads_today())
                _telegram(env, f"🛑 live-clipper cap reached ({posted} posted) — "
                               f"rest of tonight's quota goes to the post-storm")
                return 0

            subdir = f"live_{win_start}"
            rc = _run_driver(env, vid, (win_start, win_end), subdir, 1)
            if rc == 0:
                try:
                    rows = json.loads((RUNS / vid / subdir / "clips.json").read_text()).get("clips", [])
                    done = [c for c in rows if c.get("yt_video_id")]
                    if done:
                        done[0]["_subdir"] = subdir
                        _ledger_window(vid, win_start, done[0])
                        _count_upload()
                        posted += 1
                        log.info("clipper.posted", n=posted, short=done[0]["yt_video_id"])
                    else:
                        log.info("clipper.window_nothing_published", subdir=subdir)
                except Exception as e:  # noqa: BLE001
                    log.warning("clipper.ledger_failed", error=str(e)[:120])
            else:
                log.warning("clipper.driver_failed", rc=rc, subdir=subdir)
            time.sleep(a.interval)
        except KeyboardInterrupt:
            log.info("clipper.stopped_keyboard")
            return 0
        except Exception as e:  # noqa: BLE001
            log.warning("clipper.error", error=str(e)[:150])
            time.sleep(120)


if __name__ == "__main__":
    sys.exit(main())
