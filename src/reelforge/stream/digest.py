"""Telegram digest + REVIEW.md for a finished run.

Clips here are the driver's dict rows from clips.json:
{idx, start_ms, end_ms, score, why, title_hint, from_marker, meta:{file,thumb,title,...}}.

sendMessage ONLY — the empire's n8n poller owns getUpdates on this bot; calling
getUpdates from here would break the live chat agent. Digest is best-effort:
no token/chat configured → still writes REVIEW.md and returns False.
"""

from __future__ import annotations

import os
from pathlib import Path

import httpx

from reelforge.core.logging import get_logger

log = get_logger("reelforge.stream.digest")


def _fmt_window(c: dict) -> str:
    return f"{c.get('start_ms', 0) // 1000}s–{c.get('end_ms', 0) // 1000}s"


def write_review(clips: list[dict], vod: dict, run_dir: Path) -> Path:
    run_dir = Path(run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)
    lines = [
        f"# Stream run — {vod.get('title') or vod.get('id', '?')}",
        "",
        f"- VOD: {vod.get('url') or vod.get('id')}  ·  duration: {vod.get('duration_s', '?')}s",
        f"- Clips rendered: {len(clips)}",
        "",
        "| # | score | window | why | title | file |",
        "|---|---|---|---|---|---|",
    ]
    for c in clips:
        meta = c.get("meta") or {}
        title = meta.get("title") or c.get("title_hint", "")
        lines.append(
            f"| {c.get('idx', '?')} | {c.get('score', 0):.2f} | {_fmt_window(c)} "
            f"| {'; '.join((c.get('why') or [])[:3])} | {title} | `{meta.get('file', '')}` |"
        )
    if not clips:
        lines.append("| — | — | — | no highlights found | — | — |")
    path = run_dir / "REVIEW.md"
    path.write_text("\n".join(lines) + "\n")
    log.info("digest.review_written", path=str(path))
    return path


def send_digest(clips: list[dict], vod: dict, run_dir: Path) -> bool:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    chat = os.environ.get("TELEGRAM_CHAT_ID", "")
    if not token or not chat:
        log.warning("digest.skipped_no_telegram_env")
        return False
    text = [f"🎬 Stream reels ready — {vod.get('title') or vod.get('id', '?')}"]
    for c in clips:
        meta = c.get("meta") or {}
        text.append(
            f"\n#{c.get('idx', '?')} · score {c.get('score', 0):.2f} · {_fmt_window(c)}\n"
            f"why: {'; '.join((c.get('why') or [])[:2])}\n"
            f"title: {meta.get('title') or c.get('title_hint', '')}\n"
            f"approve: stream_reels.py --video {vod.get('id')} --approve \"{c.get('idx')}\""
        )
    try:
        r = httpx.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat, "text": "\n".join(text)[:4000]},
            timeout=30,
        )
        ok = r.status_code == 200
        log.info("digest.sent", ok=ok, status=r.status_code)
        return ok
    except Exception as e:  # noqa: BLE001
        log.warning("digest.send_failed", error=str(e)[:120])
        return False
