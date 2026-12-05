#!/usr/bin/env python3
"""stream_reels.py — stream VOD → vertical captioned Shorts, approval-gated publish.

Test on any public VOD:
  uv run python scripts/stream_reels.py --video URL --section 600-1200 --max-clips 2 --render
Real nightly use:
  uv run python scripts/stream_reels.py --channel "@handle" --render --digest
Approve + publish (explicit, two steps, never automatic):
  uv run python scripts/stream_reels.py --video <id> --approve "1,3" --title "1=Custom title"
  uv run python scripts/stream_reels.py --video <id> --publish
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

os.environ.setdefault("REELFORGE_PROFILE", "local")

_ROOT = Path(__file__).resolve().parents[1]
_ENV = _ROOT / ".env"
if _ENV.exists():  # same pattern as scripts/movie_recap_demo.py — never overwrite real env
    for _line in _ENV.read_text(errors="replace").splitlines():
        _line = _line.strip()
        if _line and not _line.startswith("#") and "=" in _line:
            _k, _v = _line.split("=", 1)
            os.environ.setdefault(_k, _v)

sys.path.insert(0, str(_ROOT / "src"))

from reelforge.core.logging import get_logger  # noqa: E402

log = get_logger("reelforge.stream.driver")

RUNS_DIR = _ROOT / "data/stream/runs"
VODS_DIR = _ROOT / "data/stream/vods"

_TITLE_JSON_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "description": {"type": "string"},
        "hashtags": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["title", "description", "hashtags"],
}


def _ffprobe_ms(path: Path) -> int:
    try:
        out = subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "csv=p=0", str(path)], stderr=subprocess.DEVNULL, timeout=30)
        return int(float(out.strip()) * 1000)
    except Exception:  # noqa: BLE001
        return 0


def _resolve_video_id(video: str) -> tuple[str, str]:
    """(video_id, canonical URL) from a URL or bare 11-char id."""
    v = video.strip()
    if "v=" in v:
        vid = v.split("v=", 1)[1].split("&", 1)[0]
        return vid, f"https://www.youtube.com/watch?v={vid}"
    if "youtu.be/" in v:
        vid = v.rsplit("/", 1)[-1].split("?")[0]
        return vid, f"https://www.youtube.com/watch?v={vid}"
    if len(v) == 11 and v.isalnum() and ("_" in v or "-" in v or v.isascii()):
        return v, f"https://www.youtube.com/watch?v={v}"
    return v, v


def _parse_indexes(spec: str) -> list[int]:
    out = []
    for part in spec.split(","):
        part = part.strip()
        if part.isdigit():
            out.append(int(part))
    return out


def _parse_title_overrides(specs: list[str]) -> dict[int, str]:
    out: dict[int, str] = {}
    for s in specs:
        if "=" in s:
            idx, _, title = s.partition("=")
            if idx.strip().isdigit():
                out[int(idx.strip())] = title.strip()
    return out


def _load_clips_json(run_dir: Path) -> dict:
    p = run_dir / "clips.json"
    if not p.exists():
        return {"vod": {}, "clips": []}
    try:
        return json.loads(p.read_text())
    except Exception:  # noqa: BLE001
        return {"vod": {}, "clips": []}


def _save_clips_json(run_dir: Path, data: dict) -> None:
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "clips.json").write_text(json.dumps(data, indent=2, ensure_ascii=False))


def _llm_metadata(ctx, transcript_context: str, hint: str, trends: list[str] | None = None) -> dict:
    from reelforge.providers.base import Capability

    trend_block = ""
    if trends:
        trend_block = ("\n\nTrending GTA 6 video titles this week (match the vibe/keywords, "
                       "never copy):\n" + "\n".join(f"- {t[:70]}" for t in trends[:6]))
    try:
        llm = ctx.registry.get(Capability.LLM)
        out = llm.complete_json(
            "You write YouTube Shorts metadata for a GTA 6 gaming channel (Hinglish OK, "
            "punchy, no clickbait lies, SEO-aware: reuse high-search keywords like "
            "'GTA 6', 'gameplay', 'funny moments' when natural). Output strict JSON.",
            f"Transcript context:\n{transcript_context[:900]}\n\nClip hook/hint: {hint}\n"
            f"Return JSON: title (<=70 chars), description (1-2 lines), hashtags (3, no #)."
            + trend_block,
            json_schema=_TITLE_JSON_SCHEMA,
        )
        title = (out.get("title") or hint)[:90].strip()
        desc = (out.get("description") or "")[:300].strip()
        tags = [t.lstrip("#").strip() for t in (out.get("hashtags") or []) if t][:3]
        if title:
            return {"title": title, "description": desc, "hashtags": tags or ["gta6", "gaming", "shorts"]}
    except Exception as e:  # noqa: BLE001
        log.warning("driver.llm_title_failed", error=str(e)[:120])
    return {"title": hint[:90], "description": "", "hashtags": ["gta6", "gaming", "shorts"]}


def cmd_publish(args, run_dir: Path) -> int:
    """Approval-gated publish. REFUSES any clip without an explicit approval."""
    from reelforge.stream import approval as approval_mod

    data = _load_clips_json(run_dir)
    dry_run = os.environ.get("REELFORGE__SAFETY__DRY_RUN", "true").strip().lower() not in ("false", "0")
    published_any = False
    for c in data.get("clips", []):
        idx = c["idx"]
        if not approval_mod.is_approved(run_dir, idx):
            log.info("publish.refused_no_approval", clip=idx)
            continue
        meta = c.get("meta") or {}
        reel = run_dir / meta.get("file", "")
        if not reel.exists():
            log.warning("publish.missing_file", clip=idx, file=str(reel))
            continue
        if c.get("yt_video_id"):
            log.info("publish.already_published", clip=idx, video=c["yt_video_id"])
            continue
        if dry_run:
            log.info("publish.dry_run_would_upload", clip=idx, title=meta.get("title"))
            continue

        from reelforge.core.types import PublishRequest, Snippet
        from reelforge.publish.youtube import YouTubePublisher
        from reelforge.stream import seo as seo_mod
        from reelforge.stream.groq_chunks import _make_ctx

        ctx = _make_ctx()
        reel_ref = ctx.assets.put(str(reel), tenant_id="self", kind="reel",
                                  mime="video/mp4", original_name=reel.name)
        thumb = run_dir / meta.get("thumb", "")
        thumb_ref = (ctx.assets.put(str(thumb), tenant_id="self", kind="thumb",
                                    mime="image/jpeg", original_name=thumb.name)
                     if thumb.exists() else None)
        overrides = approval_mod.read_approvals(run_dir)["titles"]
        title = overrides.get(str(idx)) or meta.get("title") or "GTA 6 clip"
        privacy = os.environ.get("REELFORGE__STREAM__PRIVACY", "unlisted")
        post = PublishRequest(
            reel_ref=reel_ref, thumb_ref=thumb_ref, platform="youtube", privacy=privacy,
            snippet=Snippet(title=title[:100],
                            description=seo_mod.seo_description(meta, data.get("vod")),
                            tags=meta.get("hashtags") or [], category_id="20"),
            hook=title[:100], body=(meta.get("description") or "")[:200],
        )
        result = YouTubePublisher().publish(post, tenant_id="self")
        c["yt_video_id"] = result.external_id
        log.info("publish.uploaded", clip=idx, video=result.external_id, privacy=privacy)
        published_any = True
        # feed the posted-ledger so later full-VOD harvests never re-post this moment
        if not getattr(args, "section", None):
            try:
                pr = RUNS_DIR / data.get("vod", {}).get("id", "unknown") / "posted_ranges.json"
                ranges = json.loads(pr.read_text()) if pr.exists() else []
                ranges.append({"start_ms": c.get("start_ms", 0), "end_ms": c.get("end_ms", 0),
                               "short": result.external_id, "subdir": "full"})
                pr.parent.mkdir(parents=True, exist_ok=True)
                pr.write_text(json.dumps(ranges, indent=1))
            except Exception:  # noqa: BLE001
                pass
        try:  # one short link ping (not a review request — it's already live)
            import httpx as _hx
            import os as _os

            tok, chat = _os.environ.get("TELEGRAM_BOT_TOKEN", ""), _os.environ.get("TELEGRAM_CHAT_ID", "")
            if tok and chat:
                _hx.post(f"https://api.telegram.org/bot{tok}/sendMessage", json={"chat_id": chat,
                         "text": f"✅ LIVE: {title[:60]} → https://youtube.com/shorts/{result.external_id}"},
                         timeout=15)
        except Exception:  # noqa: BLE001
            pass

        # pinned-style SEO comment (YouTube has no pin API — 10-sec manual pin in Studio)
        try:
            from reelforge.stream import seo as seo_mod
            from reelforge.stream.live_watch import _service

            svc, _ = _service()
            svc.commentThreads().insert(part="snippet", body={"snippet": {
                "videoId": result.external_id,
                "topLevelComment": {"snippet": {
                    "textOriginal": seo_mod.pinned_comment(meta)}}}}).execute()
            log.info("publish.seo_comment_posted", video=result.external_id,
                     note="pin manually in YT Studio for max effect")
        except Exception as e:  # noqa: BLE001
            log.warning("publish.seo_comment_failed", error=str(e)[:150])

        # cross-post the same reel to Instagram — free of YouTube quota, doubles
        # output per clip (fal CDN mirrors video+cover where Meta can fetch).
        # Self-activates once an IG connection exists; never blocks the YT flow.
        if os.environ.get("REELFORGE__STREAM__ALSO_IG", "1").strip().lower() not in ("0", "false"):
            try:
                from reelforge.publish.instagram import InstagramPublisher as _IGP

                ig_ref = ctx.assets.put(str(reel), tenant_id="self", kind="reel",
                                        mime="video/mp4", original_name=reel.name,
                                        duration_ms=c["end_ms"] - c["start_ms"],
                                        width=1080, height=1920)
                ig_thumb = (ctx.assets.put(str(thumb), tenant_id="self", kind="thumb",
                                           mime="image/jpeg", original_name=thumb.name)
                            if thumb.exists() else None)
                ig_post = PublishRequest(reel_ref=ig_ref, thumb_ref=ig_thumb, platform="instagram",
                                         privacy="public", snippet=post.snippet,
                                         hook=post.hook, body=(meta.get("description") or "")[:200])
                ig_res = _IGP().publish(ig_post, tenant_id="self")
                c["ig_media_id"] = ig_res.external_id
                log.info("publish.ig_uploaded", clip=idx, media=ig_res.external_id)
            except Exception as e:  # noqa: BLE001
                log.warning("publish.ig_skipped", clip=idx, error=str(e)[:150])
    _save_clips_json(run_dir, data)
    if published_any and not getattr(args, "section", None):  # partial runs don't consume the vod
        from reelforge.stream import vod_source as vs

        vs.mark_processed(data.get("vod", {}).get("id", "unknown"), "published")
    return 0


_DRIVER_LOCK = _ROOT / "data/stream/driver.lock"


def _acquire_lock() -> bool:
    """One driver at a time (live clipper vs stream-end autorun vs manual). rc-75 busy."""
    import atexit

    if _DRIVER_LOCK.exists():
        try:
            pid = int(_DRIVER_LOCK.read_text().strip() or "0")
            if pid and pid != os.getpid():
                os.kill(pid, 0)  # raises if that process is dead
                return False
        except (ValueError, OSError):
            pass  # stale lock — take over
    _DRIVER_LOCK.parent.mkdir(parents=True, exist_ok=True)
    _DRIVER_LOCK.write_text(str(os.getpid()))

    def _release() -> None:
        try:
            if _DRIVER_LOCK.read_text().strip() == str(os.getpid()):
                _DRIVER_LOCK.unlink(missing_ok=True)
        except OSError:
            pass

    atexit.register(_release)
    return True


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--channel", help="channel URL/@handle/UCid — pick newest unprocessed VOD")
    ap.add_argument("--video", help="video URL or id — process this VOD")
    ap.add_argument("--section", help="START-END seconds (test mode, e.g. 600-1200)")
    ap.add_argument("--stream-start", help="ISO time stream went live (maps wall-clock markers)")
    ap.add_argument("--max-clips", type=int, default=3)
    ap.add_argument("--render", action="store_true")
    ap.add_argument("--digest", action="store_true")
    ap.add_argument("--approve", help='clip indexes to approve, e.g. "1,3"')
    ap.add_argument("--title", action="append", default=[], help='override: "1=Custom title"')
    ap.add_argument("--publish", action="store_true")
    ap.add_argument("--auto-approve", action="store_true",
                    help="approve every successfully rendered clip and publish immediately "
                         "(privacy from REELFORGE__STREAM__PRIVACY; owner was explicit)")
    ap.add_argument("--vod-seo", action="store_true",
                    help="post-run: auto-chapter the VOD description from markers + clips")
    ap.add_argument("--force", action="store_true", help="reprocess even if ledger says done")
    ap.add_argument("--full-video", action="store_true",
                    help="download the full video up front (slow on throttled links); "
                         "default for full VODs is audio-first: pick on audio, fetch only winning sections")
    ap.add_argument("--list", action="store_true", help="with --channel: only list VODs")
    ap.add_argument("--run-subdir", help="isolate this run under runs/<vid>/<name> (live-window runs)")
    args = ap.parse_args()

    if not _acquire_lock():
        log.warning("driver.busy", hint="another driver run is active — skipping (rc 75)")
        return 75

    from reelforge.stream import approval as approval_mod
    from reelforge.stream import digest as digest_mod
    from reelforge.stream import vod_source as vs
    from reelforge.stream.groq_chunks import _make_ctx, transcribe_in_chunks
    from reelforge.stream.highlight_picker import pick_highlights

    # --- resolve which VOD ---
    vod: dict = {}
    if args.channel and args.list:
        for v in vs.list_vods(args.channel):
            mark = "LIVE" if v["is_live"] else (f"{(v['duration_s'] or 0)//60}m" if v["duration_s"] else "?")
            print(f"{v['id']}  {mark:>5}  {v['title'][:70]}")
        return 0
    if args.video:
        vid, url = _resolve_video_id(args.video)
        vod = {"id": vid, "url": url, "title": "", "duration_s": None}
    elif args.channel:
        vods = [v for v in vs.list_vods(args.channel) if not v["is_live"]
                and (v["duration_s"] or 0) > 600]
        if not vods:
            log.warning("driver.no_vods", channel=args.channel)
            return 1
        vod = vods[0] if args.force else next(
            (v for v in vods if not vs.already_processed(v["id"])), vods[0])
    else:
        ap.error("need --video or --channel")

    run_dir = (RUNS_DIR / vod["id"] / args.run_subdir) if args.run_subdir else (RUNS_DIR / vod["id"])

    # --- approval-only / publish-only invocations ---
    if args.approve:
        approval_mod.set_approval(run_dir, _parse_indexes(args.approve),
                                  _parse_title_overrides(args.title))
        log.info("driver.approved", vod=vod["id"], indexes=_parse_indexes(args.approve))
    if not args.render:
        return cmd_publish(args, run_dir) if args.publish else 0

    # --- ledger gate ---
    if vs.already_processed(vod["id"]) and not args.force:
        log.info("driver.skip_processed", vod=vod["id"])
        return 0

    # --- download + audio ---
    start_s = end_s = None
    if args.section:
        a, _, b = args.section.partition("-")
        start_s, end_s = int(a), (int(b) if b else None)
    video_path = None
    if start_s is not None:  # explicit test section — old exact path
        video_path = vs.download_video(vod["url"], VODS_DIR, start_s=start_s, end_s=end_s,
                                       max_height=720)
        audio_path = vs.extract_audio(video_path, run_dir / "audio.mp3")
        duration_ms = _ffprobe_ms(video_path)
    elif args.full_video:
        video_path = vs.download_video(vod["url"], VODS_DIR, max_height=1080)
        (run_dir / "audio.mp3").unlink(missing_ok=True)  # stale section-run audio
        audio_path = vs.extract_audio(video_path, run_dir / "audio.mp3")
        duration_ms = _ffprobe_ms(video_path)
    else:  # audio-first (default for full VODs): highlights from audio alone,
           # then only the winning ~30s sections get downloaded as video
        audio_src = vs.download_audio(vod["url"], VODS_DIR)
        (run_dir / "audio.mp3").unlink(missing_ok=True)  # stale section-run audio
        audio_path = vs.extract_audio(audio_src, run_dir / "audio.mp3")
        duration_ms = _ffprobe_ms(audio_path)
    if not vod.get("title"):
        vod["title"] = vod["id"]

    # --- signals ---
    ctx = _make_ctx()
    from reelforge.providers.audio_events_rms import RMSAudioEvents

    audio_ref = ctx.assets.put(str(audio_path), tenant_id="self", kind="audio",
                               mime="audio/mpeg", original_name="audio.mp3")
    events = RMSAudioEvents().analyze(audio_ref)
    energy, emphasis = events.get("energy", []), events.get("emphasis_ms", []) or events.get("emphasis", [])
    segments = transcribe_in_chunks(audio_path)
    log.info("driver.signals", energy_windows=len(energy), spikes=len(emphasis),
             segments=len(segments), duration_s=duration_ms // 1000)

    from reelforge.stream.live_markers import markers_for

    stream_start = args.stream_start
    if not stream_start and start_s is None:
        ll = _ROOT / "data/stream/last_live.json"  # live_watch saves actualStartTime
        if ll.exists():
            try:
                if json.loads(ll.read_text()).get("video_id") == vod.get("id"):
                    stream_start = json.loads(ll.read_text()).get("actual_start") or None
            except Exception:  # noqa: BLE001
                pass
    markers = markers_for(vod["id"], stream_start, duration_ms // 1000) if start_s is None else []

    clips = pick_highlights(segments=segments, energy=energy, emphasis_ms=emphasis,
                            duration_ms=duration_ms or len(energy) * 1000,
                            markers_ms=markers, max_clips=args.max_clips + 2)
    if not clips:
        log.warning("driver.no_highlights", vod=vod["id"])
        return 0

    # vision re-rank: GLM looks at a frame from each candidate, keeps the best
    # (markerless picking for mute streams; free; falls back on failure)
    try:
        from reelforge.stream.vision_rerank import rerank

        clips = rerank(vod["url"], clips, args.max_clips)
    except Exception as e:  # noqa: BLE001
        log.warning("driver.vision_rerank_skip", error=str(e)[:120])
        clips = clips[:args.max_clips]

    # flood-mode dedupe: never re-post a moment the live clipper already published
    if start_s is None:
        pr = RUNS_DIR / vod["id"] / "posted_ranges.json"
        if pr.exists():
            try:
                ranges = json.loads(pr.read_text())
            except Exception:  # noqa: BLE001
                ranges = []

            def _posted(c) -> bool:
                mid = (c.start_ms + c.end_ms) / 2
                return any(r["start_ms"] - 45000 <= mid <= r["end_ms"] + 45000 for r in ranges)

            n0 = len(clips)
            clips = [c for c in clips if not _posted(c)]
            if n0 != len(clips):
                log.info("driver.dedupe_live_posted", dropped=n0 - len(clips), kept=len(clips))

    # --- render + metadata ---
    if args.render:
        from reelforge.render.ffmpeg_render import render_reel
        from reelforge.stream import bgm as bgm_mod
        from reelforge.stream import seo as seo_mod
        from reelforge.stream.thumbnail_card import make_styled_thumbnail

        trends = seo_mod.trend_keywords()

        for i, c in enumerate(clips, start=1):
            try:
                dur_ms = c.end_ms - c.start_ms
                if video_path is None:  # audio-first: fetch just this clip's section;
                    # re-transcribe the SECTION so captions share its exact timebase
                    # (immune to yt-dlp keyframe snap drift), ±4s pad covers it.
                    sec_start = max(0, c.start_ms // 1000 - 4)
                    sec_end = c.end_ms // 1000 + 4
                    clip_video = vs.download_video(vod["url"], run_dir, start_s=sec_start,
                                                   end_s=sec_end, max_height=1080)
                    base_ms = sec_start * 1000
                    clip_audio = vs.extract_audio(clip_video, run_dir / f"clip_{i}_a.mp3")
                    cap_segs = transcribe_in_chunks(clip_audio)
                else:
                    clip_video, base_ms, cap_segs = video_path, 0, segments
                rel_start = c.start_ms - base_ms
                # phrase-level captions: merge segments into 3-7 word / ≤2.8s
                # groups — reads naturally over gameplay (word-karaoke was HUGE)
                caps = []
                buf: list | None = None  # [start_ms, end_ms, text, word_count]
                for seg in cap_segs:
                    t = seg.text.strip()
                    if not t or seg.end_ms <= rel_start or seg.start_ms >= rel_start + dur_ms:
                        continue
                    wc = len(t.split())
                    if buf and (buf[3] + wc > 7 or seg.end_ms - buf[0] > 2800):
                        caps.append({"start_ms": max(0, buf[0] - rel_start),
                                     "end_ms": min(dur_ms, buf[1] - rel_start),
                                     "text": buf[2][:90]})
                        buf = None
                    if buf is None:
                        buf = [seg.start_ms, seg.end_ms, t, wc]
                    else:
                        buf[1], buf[2], buf[3] = seg.end_ms, buf[2] + " " + t, buf[3] + wc
                if buf:
                    caps.append({"start_ms": max(0, buf[0] - rel_start),
                                 "end_ms": min(dur_ms, buf[1] - rel_start),
                                 "text": buf[2][:90]})
                manifest = {
                    "width": 1080, "height": 1920,
                    "hook": {"text": c.title_hint, "ms_range": [0, min(2500, dur_ms)]},
                    "cta": {"text": "Follow for GTA 6 daily clips",
                            "ms_range": [max(0, dur_ms - 2500), dur_ms]},
                    "captions": caps,
                    "visual_effects": {"progress_bar": True},
                }
                reel_path = run_dir / f"clip_{i}.mp4"
                render_reel(source=clip_video, clip_start_ms=rel_start,
                            clip_end_ms=rel_start + dur_ms,
                            manifest=manifest, reframe=None, out_path=reel_path)
                # ducked BGM under the clip (royalty-free library; REELFORGE__STREAM__BGM=0 off)
                if bgm_mod.bgm_enabled():
                    track = bgm_mod.pick_bgm(seed=i)
                    if track:
                        try:
                            mixed = bgm_mod.mix_bgm(reel_path, run_dir / f"clip_{i}_bgm.mp4", track)
                            mixed.replace(reel_path)
                        except Exception as e:  # noqa: BLE001
                            log.warning("driver.bgm_failed", clip=i, error=str(e)[:150])
                thumb_path = make_styled_thumbnail(reel_path, run_dir / f"clip_{i}_thumb.jpg",
                                                   hook_text=c.title_hint, at_s=1.0)
                transcript_ctx = " ".join(
                    s.text for s in segments if c.start_ms - 30000 <= s.start_ms <= c.end_ms + 30000)
                c.meta = {"file": reel_path.name, "thumb": thumb_path.name,
                          **_llm_metadata(ctx, transcript_ctx, c.title_hint, trends)}
                log.info("driver.clip_done", clip=i, score=c.score, file=reel_path.name)
            except Exception as e:  # noqa: BLE001
                log.warning("driver.clip_failed", clip=i, error=str(e)[:200])

    data = _load_clips_json(run_dir)
    data["vod"] = vod
    existing = {c.get("idx"): c for c in data.get("clips", [])}
    rows = []
    for i, c in enumerate(clips, start=1):
        row = existing.get(i) or {"idx": i}
        row.update({"idx": i, "start_ms": c.start_ms, "end_ms": c.end_ms, "score": c.score,
                    "why": c.why, "title_hint": c.title_hint, "from_marker": c.from_marker})
        if getattr(c, "meta", None):
            row["meta"] = c.meta
        rows.append(row)
    data["clips"] = rows
    _save_clips_json(run_dir, data)

    digest_mod.write_review(rows, vod, run_dir)
    if args.digest:
        digest_mod.send_digest(rows, vod, run_dir)
    if args.render and start_s is None:  # section runs are partial — don't consume the vod
        vs.mark_processed(vod["id"], "rendered")

    if args.vod_seo and start_s is None:
        try:
            from reelforge.stream import vod_seo as vod_seo_mod
            from reelforge.stream.live_markers import markers_detailed

            chapters = markers_detailed(vod["id"], stream_start, duration_ms // 1000)
            chapters += [(c["start_ms"], (c.get("title_hint") or f"clip {c['idx']}")[:60])
                         for c in rows]
            if chapters:
                vod_seo_mod.update_vod_seo(
                    vod["id"], chapters=chapters,
                    extra_description="🎬 Shorts from this stream daily — SUBSCRIBE 🔔")
        except Exception as e:  # noqa: BLE001
            log.warning("driver.vod_seo_failed", error=str(e)[:150])

    log.info("driver.done", vod=vod["id"], clips=len(rows), run_dir=str(run_dir))

    # fully automatic mode: everything rendered well enough → approve + publish now
    if args.auto_approve and args.render:
        idxs = [r["idx"] for r in rows if (r.get("meta") or {}).get("file")]
        if idxs:
            approval_mod.set_approval(run_dir, idxs)
            log.info("driver.auto_approved", clips=idxs)
            return cmd_publish(args, run_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
