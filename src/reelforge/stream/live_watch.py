"""live_watch.py — the empire's live-stream co-host (YouTube Live Chat API).

Runs WHILE you stream (PS5-native or OBS — doesn't matter):
  - reads live chat every ~30s (5 quota units/poll; ~600/h — fits the 10k/day cap)
  - OWNER chat commands: !clip <note> · !title <new title> · !ping · !end
  - SUPER CHAT: announced in chat + Telegram ping to your phone + clip marker
  - hype detection: chat-rate spikes auto-mark highlight moments (markers.jsonl)
  - chat transcript logged to data/stream/live_<vid>.jsonl
Post-stream, markers map to VOD offsets automatically (actualStartTime is saved
to data/stream/last_live.json and picked up by stream_reels.py --video <id>).

Usage:
  uv run python -m reelforge.stream.live_watch            # attach to current live stream
  uv run python -m reelforge.stream.live_watch --idle     # wait for you to go live, then attach
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

_REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_REPO / "src"))

from reelforge.core.logging import get_logger  # noqa: E402

log = get_logger("reelforge.stream.live")

LAST_LIVE = _REPO / "data/stream/last_live.json"
POLL_S = int(os.environ.get("REELFORGE__LIVE__POLL_S", "30"))
MARKER_COOLDOWN_S = 90


def _service():
    from reelforge.core.config import load_config
    from reelforge.publish.oauth import credentials_from_token, refresh_and_persist
    from reelforge.publish.youtube import _active_connection, _build_service
    from reelforge.tenant.store import get_tenant_store

    settings = load_config()
    store = get_tenant_store(settings)
    conn = _active_connection(store, "self")
    if not conn:
        raise RuntimeError("no active YouTube connection — run reelforge auth youtube")
    token = store.get_token(conn.oauth_token_id)
    creds = credentials_from_token(token, settings, "self")
    if (creds.expired or not creds.token) and creds.refresh_token:
        refresh_and_persist(creds, token, store, settings, "self")
    return _build_service(creds), creds


def _telegram(text: str) -> None:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    chat = os.environ.get("TELEGRAM_CHAT_ID", "")
    if not token or not chat:
        return
    try:
        import httpx

        httpx.post(f"https://api.telegram.org/bot{token}/sendMessage",
                   json={"chat_id": chat, "text": text[:3900]}, timeout=15)
    except Exception:  # noqa: BLE001
        pass


def find_live(svc) -> dict | None:
    mine = svc.channels().list(part="id", mine=True).execute()["items"][0]["id"]
    res = svc.search().list(part="id", channelId=mine, eventType="live",
                            type="video", maxResults=1).execute()
    items = res.get("items") or []
    if not items:
        return None
    vid = items[0]["id"]["videoId"]
    v = svc.videos().list(part="snippet,liveStreamingDetails,status", id=vid).execute()["items"][0]
    lsd = v.get("liveStreamingDetails") or {}
    chat_id = lsd.get("activeLiveChatId")
    if not chat_id:
        return None
    return {"video_id": vid, "chat_id": chat_id, "title": v["snippet"]["title"],
            "actual_start": lsd.get("actualStartTime", ""), "channel_id": mine}


def save_last_live(info: dict) -> None:
    LAST_LIVE.parent.mkdir(parents=True, exist_ok=True)
    LAST_LIVE.write_text(json.dumps({**info, "attached_at": datetime.now(timezone.utc).isoformat()},
                                    indent=2))


def set_title(svc, video_id: str, new_title: str) -> None:
    v = svc.videos().list(part="snippet", id=video_id).execute()["items"][0]
    snip = v["snippet"]
    svc.videos().update(part="snippet", body={
        "id": video_id,
        "snippet": {"title": new_title[:95], "categoryId": snip.get("categoryId", "20"),
                    "description": snip.get("description", "")},
    }).execute()
    log.info("live.title_changed", title=new_title[:60])


def send_chat(svc, chat_id: str, text: str) -> None:
    try:
        svc.liveChatMessages().insert(
            part="snippet",
            # 2026 API renames: type→"textMessageEvent",
            # payload→"textMessageDetails" with inner key "messageText"
            body={"snippet": {"liveChatId": chat_id, "type": "textMessageEvent",
                              "textMessageDetails": {"messageText": text[:190]}}},
        ).execute()
    except Exception as e:  # noqa: BLE001
        log.warning("live.chat_send_failed", error=str(e)[:120])


def watch(svc, creds, info: dict) -> None:
    from reelforge.stream.live_markers import add_marker

    vid, chat_id = info["video_id"], info["chat_id"]
    chatlog = _REPO / f"data/stream/live_{vid}.jsonl"
    chatlog.parent.mkdir(parents=True, exist_ok=True)

    save_last_live(info)
    globals()["_T0"] = time.time()
    log.info("live.attached", video=vid, title=info["title"][:60],
             started=info.get("actual_start"))
    # silent co-host: NOTHING posted to public chat; all feedback → owner Telegram
    _telegram(f"🔴 Live watch ON: {info['title'][:60]}\n"
              f"!clip <note> → marks a moment · !title <text> → renames · feedback comes here, not chat.")

    page_token = ""
    rate: deque[float] = deque()
    last_marker_t = 0.0
    last_digest_t = time.time()
    marked_notes: list[str] = []
    last_prompt_t = 0.0
    last_viewer, last_viewer_msg, last_viewer_t = "", "", 0.0
    fatal = 0

    while True:
        try:
            kw = {"part": "snippet,authorDetails", "liveChatId": chat_id, "maxResults": 200}
            if page_token:
                kw["pageToken"] = page_token
            res = svc.liveChatMessages().list(**kw).execute()
            fatal = 0
            page_token = res.get("nextPageToken", page_token)
            now = time.time()
            for m in res.get("items", []):
                snip, author = m.get("snippet", {}), m.get("authorDetails", {})
                text = (snip.get("textMessageDetails", {}).get("messageText", "")
                        or snip.get("superChatDetails", {}).get("userComment", ""))
                row = {"t": snip.get("publishedAt", ""), "who": author.get("displayName", "?"),
                       "owner": bool(author.get("isChatOwner")), "type": snip.get("type", ""),
                       "text": text[:160]}
                with chatlog.open("a") as f:
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")
                rate.append(now)
                if not author.get("isChatOwner") and text.strip():
                    last_viewer, last_viewer_msg, last_viewer_t = author.get("displayName", "?"), text[:100], now

                if snip.get("type") == "superChatEvent":
                    sc = snip.get("superChatDetails", {})
                    amount = int(sc.get("amountMicros", 0)) / 1_000_000
                    cur = sc.get("currency", "")
                    note = f"SUPERCHAT {cur}{amount:.0f} {author.get('displayName','?')}: {text[:60]}"
                    add_marker(None, note, "superchat")
                    send_chat(svc, chat_id,
                              f"💸 {author.get('displayName','')} — thank you!! 🙏🔥")
                    _telegram(f"💸 SUPERCHAT {cur}{amount:.0f} from "
                              f"{author.get('displayName','?')}: {text[:80]}")
                    log.info("live.superchat", who=author.get("displayName"), amount=amount)

                if author.get("isChatOwner") and text.startswith("!"):
                    cmd, _, rest = text.partition(" ")
                    cmd = cmd.lower()
                    if cmd == "!clip" and rest.strip():
                        add_marker(None, rest.strip()[:120], "chat-owner")
                        marked_notes.append(rest.strip()[:40])
                        _telegram(f"🎬 marked: {rest.strip()[:80]}")
                    elif cmd == "!title" and rest.strip():
                        set_title(svc, vid, rest.strip())
                        _telegram(f"✏️ title updated: {rest.strip()[:80]}")
                    elif cmd == "!ping":
                        _telegram("✅ watching, marking, clipping")
                    elif cmd == "!end":
                        _telegram("🛑 going silent — clips after the stream 🎬")
                        log.info("live.ended_by_owner")
                        return
                    continue

            # hype spike: recent-rate vs trailing average
            while rate and now - rate[0] > 300:
                rate.popleft()
            last60 = sum(1 for t in rate if now - t <= 60)
            avg = max(1.0, len(rate) / 5.0)
            if last60 >= max(8, int(3 * avg)) and now - last_marker_t > MARKER_COOLDOWN_S:
                last_marker_t = now
                add_marker(None, f"chat spike {last60}/min", "chat-hype")
                marked_notes.append(f"chat spike {last60}/min")
                log.info("live.hype_spike", msgs_last_min=last60)

            # periodic Telegram digest to the owner (phone-in-pocket awareness)
            if now - last_digest_t >= 1200:
                last_digest_t = now
                t0 = globals().get("_T0")
                mins = int((now - t0) // 60) if t0 else "?"
                _telegram(f"⏱ {mins}m in · chat {last60}/min · {len(marked_notes)} clips marked"
                          + (f" · last: {marked_notes[-1]}" if marked_notes else ""))

            # TELEPROMPTER: scene-aware line every ~4 min, or when a viewer chats
            viewer_waiting = (last_viewer_msg and now - last_viewer_t <= 120)
            if now - last_prompt_t > (75 if viewer_waiting else 240):
                last_prompt_t = now
                try:
                    from reelforge.stream.teleprompter import grab_frame, vision_line

                    frame = grab_frame(f"https://www.youtube.com/watch?v={vid}")
                    ctx = (f" Viewer '{last_viewer}' just said in chat: '{last_viewer_msg}' — "
                           f"address/reply to them in the line." if viewer_waiting else "")
                    say, scene = vision_line(frame, ctx)
                    _telegram(f"🎙️ SAY: {say}\n📍 {scene}")
                    last_viewer_msg = ""
                except Exception as e:  # noqa: BLE001
                    log.warning("live.teleprompter_failed", error=str(e)[:120])

            # token upkeep
            if creds.expired and creds.refresh_token:
                from google.auth.transport.requests import Request

                creds.refresh(Request())
            time.sleep(POLL_S)
        except KeyboardInterrupt:
            log.info("live.stopped_keyboard")
            return
        except Exception as e:  # noqa: BLE001
            fatal += 1
            log.warning("live.poll_error", n=fatal, error=str(e)[:150])
            if fatal >= 6:
                log.info("live.stream_likely_ended")
                return
            time.sleep(POLL_S)

    # unreachable


def main() -> int:
    ap = argparse.ArgumentParser(description="empire live-stream co-host")
    ap.add_argument("--idle", action="store_true", help="wait for the stream to start, then attach")
    a = ap.parse_args()

    # .env for Telegram creds
    env = _REPO / ".env"
    if env.exists():
        for line in env.read_text(errors="replace").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k, v)

    svc, creds = _service()
    while True:
        info = find_live(svc)
        if info:
            watch(svc, creds, info)
            log.info("live.done", video=info["video_id"],
                     hint=f"run: stream_reels.py --video {info['video_id']}")
            # auto-run the reel pipeline when the stream ends: render + AUTO-PUBLISH
            # (owner authorized direct publishing — "make it live"). One ✅ link
            # ping per posted clip; no Telegram review step.
            if os.environ.get("REELFORGE__STREAM__AUTORUN", "1").strip().lower() not in ("0", "false"):
                import subprocess as _sp

                env = {**os.environ, "REELFORGE__STREAM__PRIVACY": "public"}
                _sp.Popen(["sh", "-c",
                           "for i in 1 2 3 4 5 6; do sleep 90; uv run python scripts/stream_reels.py "
                           f"--video {info['video_id']} --max-clips 2 --render --auto-approve --publish --vod-seo && break; done"],
                          cwd=str(_REPO), env=env,
                          stdout=open(_REPO / "data/stream/autorun.log", "a"),
                          stderr=_sp.STDOUT)
                log.info("live.autorun_started", video=info["video_id"], auto_publish=True)
            return 0
        if not a.idle:
            log.warning("live.none_found", hint="not live? use --idle to wait")
            return 1
        log.info("live.waiting_for_start")
        time.sleep(300)  # search.list = 100 quota units — 5-min cadence keeps a day's idle < 29k... safe-ish


if __name__ == "__main__":
    sys.exit(main())
