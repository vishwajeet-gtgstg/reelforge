#!/usr/bin/env python3
"""growth_comments.py — audience growth engine (user-directed, spam-safe).

Two loops:
  viral  — find FRESH high-view GTA 6 videos by other creators, post ONE genuine,
           specific, Hinglish comment each (no links, no self-promo text — the
           channel profile does the work). Human cadence + jitter + daily cap.
  own    — reply to every unanswered comment on OUR Shorts (creator replies =
           algorithm + social proof).

Usage:
  uv run python scripts/growth_comments.py --once --mode viral   # one comment now
  uv run python scripts/growth_comments.py --daemon              # all day at human pace

Ledger: data/stream/commented.jsonl (never comment same video twice).
Quota: ~50 units/comment + 100/search-cached — kept well under the harvest budget.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import random
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

os.environ.setdefault("REELFORGE_PROFILE", "local")
_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_ROOT / "src"))
sys.path.insert(0, str(_ROOT / "scripts"))

from reelforge.core.logging import get_logger  # noqa: E402

log = get_logger("reelforge.growth")

LEDGER = _ROOT / "data/stream/commented.jsonl"
CANDIDATES = _ROOT / "data/stream/comment_candidates.json"


def _env_setup() -> None:
    p = _ROOT / ".env"
    if p.exists():
        for line in p.read_text(errors="replace").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k, v)


def _svc():
    from stream_live_clipper import _env  # reuse env loader
    _env()
    from reelforge.stream.live_watch import _service

    return _service()[0]


def _already(video_id: str) -> bool:
    if not LEDGER.exists():
        return False
    return any(json.loads(l).get("video_id") == video_id
               for l in LEDGER.read_text().splitlines() if l.strip())


def _mark(video_id: str, mode: str, text: str) -> None:
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    with LEDGER.open("a") as f:
        f.write(json.dumps({"video_id": video_id, "mode": mode, "ts": datetime.now(timezone.utc).isoformat(),
                            "text": text[:80]}) + "\n")


def find_candidates(svc, mine_channel: str) -> list[dict]:
    """Fresh (≤36h) GTA 6 videos by OTHERS, most-viewed first; cached 6h."""
    if CANDIDATES.exists() and time.time() - CANDIDATES.stat().st_mtime < 6 * 3600:
        try:
            return [c for c in json.loads(CANDIDATES.read_text()) if not _already(c["video_id"])]
        except Exception:  # noqa: BLE001
            pass
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=36)).strftime("%Y-%m-%dT%H:%M:%SZ")
    res = svc.search().list(part="snippet", q="GTA 6", type="video", order="viewCount",
                            publishedAfter=cutoff, maxResults=20).execute()
    out = []
    for it in res.get("items", []):
        vid, snip = it["id"]["videoId"], it["snippet"]
        if snip.get("channelId") == mine_channel or _already(vid):
            continue
        out.append({"video_id": vid, "title": snip.get("title", "")[:100],
                    "channel": snip.get("channelTitle", "")})
    CANDIDATES.parent.mkdir(parents=True, exist_ok=True)
    CANDIDATES.write_text(json.dumps(out, indent=1))
    log.info("growth.candidates", n=len(out))
    return out


def draft_comment(video: dict) -> str:
    """GLM drafts ONE genuine, specific comment. Hard rules in prompt."""
    import httpx

    key = _zai_key()
    if not key:
        return "This is insane 🔥 the physics just keep surprising me"
    r = httpx.post("https://api.z.ai/api/anthropic/v1/messages",
                   headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
                   json={"model": "glm-4.6-flash", "max_tokens": 600, "messages": [{"role": "user", "content":
                       "You write ONE YouTube comment as an excited Indian GTA fan (Hinglish OK, English OK). "
                       "Video title: '" + video["title"][:90] + "' by " + video["channel"][:40] + ".\n"
                       "HARD RULES: 1-2 sentences MAX. Reference something SPECIFIC from the title. "
                       "Genuine fan energy or a sharp observation. NO links, NO asking to check any channel, "
                       "NO generic 'nice video'. At most one emoji. Output ONLY the comment text."}]},
                   timeout=60)
    text = "".join(b.get("text", "") for b in r.json().get("content", []) if b.get("type") == "text")
    text = " ".join(text.split()).strip().strip('"')
    if not text or "http" in text.lower() or len(text) > 300:
        return _fallback_comment(video)
    return text


def _fallback_comment(video: dict) -> str:
    """Deterministic-but-varied drafts when the LLM is unreachable — still title-specific."""
    t = video["title"].strip().rstrip("!.-").lower()
    kw = next((w for w in ("police", "chase", "funny", "mission", "leak", "trailer", "map",
                           "physics", "walkthrough", "ending", "graphics", "online") if w in t), None)
    opts = [
        f'The {kw or "detail"} in this one is wild 😳 Rockstar really cooked',
        f'Watched this twice — the {kw or "moment"} at the start is unreal 🔥',
        f'This is exactly why {kw or "GTA 6"} content hits different, no game comes close',
        f'Bro casually did what took me 50 tries 😂 respect',
    ]
    return random.choice(opts)


def _zai_key() -> str:
    from pathlib import Path as _P

    k = os.environ.get("ZAI_API_KEY") or os.environ.get("ZAI_KEY")
    if k:
        return k
    p = _P.home() / ".claude/.zai_key"
    if p.exists():
        return p.read_text().splitlines()[0].strip()
    return ""


def comment_on(svc, video: dict, text: str) -> None:
    svc.commentThreads().insert(part="snippet", body={"snippet": {
        "videoId": video["video_id"],
        "topLevelComment": {"snippet": {"textOriginal": text}}}}).execute()


def reply_to_own(svc, mine_channel: str) -> int:
    """Reply to every unanswered comment on our recent uploads."""
    vids = svc.search().list(part="snippet", channelId=mine_channel, type="video",
                             order="date", maxResults=10).execute()
    replied = 0
    for it in vids.get("items", []):
        vid = it["id"]["videoId"]
        if _already("own:" + vid + ":*"):
            continue
        threads = svc.commentThreads().list(part="snippet", videoId=vid,
                                             order="time", maxResults=20).execute()
        for t in threads.get("items", []):
            top, total = t["snippet"]["topLevelComment"]["snippet"], t["snippet"].get("totalReplyCount", 0)
            if total or top.get("authorChannelId", {}).get("value") == mine_channel:
                continue
            who = top.get("authorDisplayName", "friend")
            text = (f"@{who} bhai thanks for watching! 🔥 more GTA 6 clips daily — we're just getting started"
                    if random.random() < 0.5 else
                    f"@{who} appreciate you! next stream's gonna be crazier 😤")
            svc.comments().insert(part="snippet", body={"snippet": {
                "parentId": t["id"], "videoId": vid, "textOriginal": text}}).execute()
            replied += 1
            time.sleep(random.uniform(20, 45))
        _mark("own:" + vid + ":*", "own-scan", "")
    return replied


def run_once(mode: str, dry: bool = False) -> dict:
    svc = _svc()
    mine = svc.channels().list(part="id", mine=True).execute()["items"][0]["id"]
    if mode == "own":
        n = reply_to_own(svc, mine)
        return {"mode": "own", "replied": n}
    cands = find_candidates(svc, mine)
    if not cands:
        return {"mode": "viral", "result": "no fresh candidates"}
    v = cands[0]
    text = draft_comment(v)
    if dry:
        return {"mode": "viral", "video": v["title"][:60], "draft": text, "dry": True}
    comment_on(svc, v, text)
    _mark(v["video_id"], "viral", text)
    log.info("growth.commented", video=v["video_id"], text=text[:60])
    return {"mode": "viral", "video": v["title"][:60], "posted": text}


def main() -> int:
    ap = argparse.ArgumentParser(description="audience growth engine")
    ap.add_argument("--mode", choices=("viral", "own"), default="viral")
    ap.add_argument("--once", action="store_true", help="one action then exit")
    ap.add_argument("--dry", action="store_true", help="draft only, don't post")
    ap.add_argument("--daily-cap", type=int, default=14, help="viral comments/day")
    a = ap.parse_args()
    _env_setup()

    if a.once or a.dry:
        print(json.dumps(run_once(a.mode, a.dry), ensure_ascii=False, indent=1))
        return 0

    posted_today = 0
    while posted_today < a.daily_cap:
        try:
            r = run_once("viral")
            if r.get("posted"):
                posted_today += 1
            r2 = run_once("own")
            if r2.get("replied"):
                log.info("growth.own_replies", n=r2["replied"])
        except Exception as e:  # noqa: BLE001
            log.warning("growth.error", error=str(e)[:150])
        time.sleep(random.uniform(1500, 2600))  # 25-43 min — human pace
    log.info("growth.cap_reached", posted=posted_today)
    return 0


if __name__ == "__main__":
    sys.exit(main())
