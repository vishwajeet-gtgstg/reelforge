#!/usr/bin/env python3
"""AI Visibility Audit — BROWSER-rendered master video (real ChatGPT + real audit look).

Replaces the slide version: each beat is a self-contained HTML scene rendered by real
Chromium via Playwright, with genuine CSS/JS animation (typing cursor, streaming text,
count-up, animated score ring). Captured to video and muxed with an Indian-English
neural voiceover (edge-tts — free, no quota).

Pipeline:  HTML scene → Playwright recordVideo (1920x1080)  ┐
           narration → edge-tts mp3                          ┤→ ffmpeg mux → per-scene mp4
                                                              ┘
           concat all scenes → master_video.mp4

Usage:
  uv run python scripts/audit_browser_video.py shot scene1_search      # quick screenshots to validate
  uv run python scripts/audit_browser_video.py render scene1_search    # one scene (video+tts+mp4)
  uv run python scripts/audit_browser_video.py                          # all scenes + concat
"""
from __future__ import annotations

import asyncio
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCENES_DIR = Path(__file__).resolve().parent / "audit_scenes"
OUT_DIR = ROOT / "data" / "audit_campaign"
WORK = OUT_DIR / "_browser_work"
OUT_PATH = OUT_DIR / "master_video.mp4"

VOICE = "en-IN-NeerjaExpressiveNeural"  # female Indian-English — expressive, more natural (or set to 20-char ElevenLabs ID)
RATE = "+16%"                            # speed requested by user (+16%)
FPS = 30

# (scene_key, html_file, narration). Durations come from the TTS itself.
SCENES = [
    ("01_search", "scene1_search.html",
     "You're losing customers you'll never even see. Watch this. "
     "This is how your next customer searches now. Not Google. "
     "ChatGPT. Gemini. And Google's new A-I mode."),
    ("02_answer", "scene2_answer.html",
     "They don't show ten blue links anymore. They print ONE answer. Three names. "
     "And if you're not one of them... you don't exist to that customer."),
    ("03_score", "scene3_score.html",
     "And here's the part nobody tells you. It's not about your Google reviews "
     "or your website. The A-I either 'knows' you as a trusted entity — or it doesn't. "
     "For most local businesses, it doesn't. We've audited hundreds. "
     "Average score? Under twenty out of one hundred."),
    ("04_audit", "scene4_audit.html",
     "This is our audit. It shows your A-I Visibility Score, exactly who ChatGPT "
     "and Gemini recommend instead of you, and why. "
     "I've attached YOUR personal audit to this message. Open it — your score is on page one."),
    ("05_cta", "scene5_cta.html",
     "If it's low, don't panic — this is fixable, usually faster than traditional S-E-O. "
     "Reply 'AUDIT' and I'll send you the three things that flip your score. "
     "Or grab a ten-minute slot — the link's in the message. Talk soon."),
]


# --------------------------------------------------------------------------- #
# TTS
# --------------------------------------------------------------------------- #
def tts(text: str, mp3: Path) -> float:
    if len(VOICE) == 20 or VOICE.startswith("elevenlabs:"):
        import httpx
        import os
        from dotenv import load_dotenv
        load_dotenv()
        key = os.environ.get("ELEVENLABS_API_KEY")
        if not key:
            raise ValueError("ELEVENLABS_API_KEY not found in .env")
        voice_id = VOICE.replace("elevenlabs:", "")
        url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}/stream?output_format=mp3_44100_128"
        headers = {
            "xi-api-key": key,
            "content-type": "application/json",
            "accept": "audio/mpeg"
        }
        payload = {
            "text": text,
            "model_id": "eleven_multilingual_v2",
            "voice_settings": {
                "stability": 0.5,
                "similarity_boost": 0.75
            }
        }
        r = httpx.post(url, headers=headers, json=payload, timeout=60.0)
        if r.status_code != 200:
            raise RuntimeError(f"ElevenLabs error: {r.status_code} - {r.text}")
        mp3.write_bytes(r.content)
    else:
        import edge_tts
        asyncio.run(edge_tts.Communicate(text, VOICE, rate=RATE).save(str(mp3)))
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(mp3)])
    return float(out.decode().strip())


# --------------------------------------------------------------------------- #
# Playwright capture
# --------------------------------------------------------------------------- #
def capture_video(html: Path, dur: float, out_webm: Path):
    """Record `html` for `dur` seconds at 1920x1080 → webm."""
    from playwright.sync_api import sync_playwright
    vdir = out_webm.parent
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(
            viewport={"width": 1920, "height": 1080}, device_scale_factor=1,
            record_video_dir=str(vdir), record_video_size={"width": 1920, "height": 1080},
        )
        page = ctx.new_page()
        page.goto(html.as_uri())
        page.wait_for_load_state("networkidle")
        try:
            page.evaluate("document.fonts && document.fonts.ready")
        except Exception:
            pass
        page.wait_for_timeout(int(dur * 1000) + 600)   # let animation finish + hold
        page.close()
        src = Path(page.video.path())
        ctx.close(); browser.close()
    shutil.move(str(src), str(out_webm))


def capture_shots(html: Path, times: list[float], prefix: Path):
    """Quick PNG screenshots at given seconds — fast visual validation."""
    from playwright.sync_api import sync_playwright
    pngs = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(viewport={"width": 1920, "height": 1080}, device_scale_factor=1)
        page = ctx.new_page()
        page.goto(html.as_uri())
        page.wait_for_load_state("networkidle")
        for t in times:
            page.wait_for_timeout(int(t * 1000))
            png = Path(str(prefix) + f"_t{int(t)}.png")
            page.screenshot(path=str(png))
            pngs.append(png)
        browser.close()
    return pngs


# --------------------------------------------------------------------------- #
# ffmpeg
# --------------------------------------------------------------------------- #
def mux(webm: Path, mp3: Path, out_mp4: Path):
    subprocess.run(
        ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
         "-i", str(webm), "-i", str(mp3),
         "-c:v", "libx264", "-crf", "20", "-preset", "medium", "-pix_fmt", "yuv420p",
         "-r", str(FPS),
         "-c:a", "aac", "-b:a", "192k",
         "-shortest", str(out_mp4)], check=True)


def concat(mp4s: list[Path], out: Path):
    lst = WORK / "concat.txt"
    lst.write_text("\n".join(f"file '{m.resolve()}'" for m in mp4s))
    # re-encode on concat (webm-derived clips + audio — safest)
    subprocess.run(
        ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
         "-f", "concat", "-safe", "0", "-i", str(lst),
         "-c", "copy", str(out)], check=True)


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #
def find_scene(key: str):
    for k, html, narr in SCENES:
        if k == key or html.startswith(key) or key in k:
            return k, html, narr
    raise SystemExit(f"unknown scene: {key}")


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    WORK.mkdir(parents=True, exist_ok=True)
    args = sys.argv[1:]

    if args and args[0] == "shot":
        key = args[1]
        k, html, _ = find_scene(key)
        pngs = capture_shots(SCENES_DIR / html, [2, 6, 9, 12], WORK / f"shot_{k}")
        print("screenshots:", *[str(p) for p in pngs])
        return

    if args and args[0] == "render":
        key = args[1]
        scenes = [find_scene(key)]
    else:
        scenes = SCENES

    clips = []
    for k, html, narr in scenes:
        print(f"[{k}] tts ({VOICE})…", flush=True)
        mp3 = WORK / f"{k}.mp3"
        dur = tts(narr, mp3)
        print(f"[{k}] {dur:.1f}s → record video…", flush=True)
        webm = WORK / f"{k}.webm"
        capture_video(SCENES_DIR / html, dur, webm)
        mp4 = WORK / f"{k}.mp4"
        mux(webm, mp3, mp4)
        clips.append(mp4)
        print(f"[{k}] done → {mp4.name}", flush=True)

    if len(clips) > 1:
        print("concatenating…", flush=True)
        concat(clips, OUT_PATH)
        total = sum(_probe_dur(c) for c in clips)
    else:
        shutil.copy(clips[0], OUT_PATH)
        total = _probe_dur(clips[0])
    print(f"\n✓ DONE → {OUT_PATH}  ({total:.1f}s, {OUT_PATH.stat().st_size/1e6:.2f} MB)")


def _probe_dur(p: Path) -> float:
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(p)])
    return float(out.decode().strip())


if __name__ == "__main__":
    main()
