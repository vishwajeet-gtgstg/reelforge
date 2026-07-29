#!/usr/bin/env python3
"""AI Visibility Audit — the ONE generic master sales video (~85s, 1920x1080).

The campaign sends this same video to ~100 clients. The personalization lives in a
separate per-client PDF (their real score) — NOT in this video. The video stays fixed;
only the WhatsApp text + the attached PDF change per client. Showing a client's real
score on video = recording 100 videos (defeats the whole point).

Five segments (beats from the script):
  1. (0-10s)  Hook + live AI search (business missing)
  2. (10-30s) "One answer, three names — you're not one of them"
  3. (30-50s) "It's entity recognition, not SEO/reviews" + avg score <20/100
  4. (50-70s) Flash a SAMPLE audit (blurred names, big 18/100) + "YOURS is attached"
  5. (70-85s) Reply "AUDIT" / book a 10-min call

Pipeline: Pillow slide PNGs (one per segment) -> edge-tts narration (free neural TTS,
replaces the quota-exhausted ElevenLabs) -> ffmpeg assembly (slow Ken-Burns zoom + fade)
-> master_video.mp4.

Run:  cd /Users/gtgstg/reelforge && uv run python scripts/audit_master_video.py
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

# --------------------------------------------------------------------------- #
# Config
# --------------------------------------------------------------------------- #
W, H = 1920, 1080
OUT_DIR = Path(__file__).resolve().parent.parent / "data" / "audit_campaign"
WORK_DIR = OUT_DIR / "_work"
OUT_PATH = OUT_DIR / "master_video.mp4"

VOICE = "en-IN-PrabhatNeural"   # male Indian-English neural voice (free, edge-tts)
RATE = "+4%"                    # slightly energetic; keeps it under ~90s
FPS = 30

# Palette — dark, premium, "AI" feel
BG       = (11, 17, 32)         # #0B1120 deep navy
BG_PANEL = (19, 27, 48)         # #131B30
BG_RAISE = (30, 41, 66)         # #1E2942
BORDER   = (44, 58, 88)         # #2C3A58
ACCENT   = (59, 130, 246)       # #3B82F6 blue
CYAN     = (34, 211, 238)       # #22D3EE
TEXT     = (241, 245, 249)      # #F1F5F9
MUTED    = (148, 163, 184)      # #94A3B8
DIM      = (100, 116, 139)      # #647489
RED      = (239, 68, 68)        # #EF4444
GREEN    = (34, 197, 94)        # #22C55E
AMBER    = (245, 158, 11)       # #F59E0B

# Branding lower-third ("" = none). This is a personal/unbranded video.
BRAND = ""

# Fonts — heavy display + bold workhorse (no drawtext in this ffmpeg build).
_FONT_PATHS = {
    "black": "/System/Library/Fonts/Supplemental/Arial Black.ttf",
    "bold":  "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "round": "/System/Library/Fonts/Supplemental/Arial Rounded Bold.ttf",
}
_FONTS: dict[str, ImageFont.FreeTypeFont] = {}


def font(kind: str, size: int) -> ImageFont.FreeTypeFont:
    key = f"{kind}:{size}"
    if key not in _FONTS:
        _FONTS[key] = ImageFont.truetype(_FONT_PATHS[kind], size)
    return _FONTS[key]


# --------------------------------------------------------------------------- #
# Segment definitions
# --------------------------------------------------------------------------- #
@dataclass
class Segment:
    key: str
    narration: str
    render: str          # which slide renderer to call
    extras: dict = field(default_factory=dict)


SEGMENTS: list[Segment] = [
    Segment(
        key="01_hook",
        render="hook",
        narration=(
            "You're losing customers you'll never even see. Watch this. "
            "This is how your next customer searches now. Not Google. "
            "ChatGPT. Gemini. And Google's new A-I mode."
        ),
    ),
    Segment(
        key="02_names",
        render="chatgpt_response",
        narration=(
            "They don't show ten blue links anymore. They print ONE answer. Three names. "
            "And if you're not one of them... you don't exist to that customer."
        ),
    ),
    Segment(
        key="03_entity",
        render="explanation",
        narration=(
            "And here's the part nobody tells you. It's not about your Google reviews "
            "or your website. The A-I either 'knows' you as a trusted entity — or it doesn't. "
            "For most local businesses, it doesn't. We've audited hundreds. "
            "Average score? Under twenty out of one hundred."
        ),
    ),
    Segment(
        key="04_audit",
        render="audit",
        narration=(
            "This is our audit. It shows your A-I Visibility Score, exactly who ChatGPT "
            "and Gemini recommend instead of you, and why. "
            "I've attached YOUR personal audit to this message. Open it — your score is on page one."
        ),
    ),
    Segment(
        key="05_cta",
        render="cta",
        narration=(
            "If it's low, don't panic — this is fixable, usually faster than traditional S-E-O. "
            "Reply 'AUDIT' and I'll send you the three things that flip your score. "
            "Or grab a ten-minute slot — the link's in the message. Talk soon."
        ),
    ),
]


# --------------------------------------------------------------------------- #
# Pillow drawing helpers
# --------------------------------------------------------------------------- #
def rrect(d: ImageDraw.ImageDraw, xy, radius, fill=None, outline=None, width=0):
    d.rounded_rectangle(xy, radius=radius, fill=fill, outline=outline, width=width)


def text_w(d, font_, s, max_w):
    """Wrap `s` to fit `max_w` pixels using `font_`."""
    words, lines, cur = s.split(), [], ""
    for w in words:
        trial = (cur + " " + w).strip()
        if d.textlength(trial, font=font_) <= max_w:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def draw_text(d, xy, s, font_, fill, anchor="la"):
    """anchor la = left-ascender (top-left). Returns nothing."""
    d.text(xy, s, font=font_, fill=fill, anchor=anchor)


def centered_block(base: Image.Image, lines, font_, fill, y_center, line_gap=14):
    """Draw a centered multi-line block, vertically centered at y_center."""
    d = ImageDraw.Draw(base)
    ascent, descent = font_.getmetrics()
    lh = ascent + descent + line_gap
    total = lh * len(lines) - line_gap
    y = y_center - total / 2
    for ln in lines:
        w = d.textlength(ln, font=font_)
        d.text(((W - w) / 2, y), ln, font=font_, fill=fill)
        y += lh


def blurred_text(size, text_lines, font_, fill, radius=7):
    """Render text, blur it, return an RGBA image (the 'redacted' look)."""
    img = Image.new("RGBA", size, (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    y = 8
    for ln in text_lines:
        w = d.textlength(ln, font=font_)
        d.text(((size[0] - w) / 2, y), ln, font=font_, fill=fill)
        y += font_.getmetrics()[0] + 16
    return img.filter(ImageFilter.GaussianBlur(radius))


def base_canvas():
    """Deep-navy background with a soft radial-ish glow + subtle grid."""
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img, "RGBA")
    # two soft accent glows (cheap radial: stacked translucent ellipses)
    for r, a in [(900, 10), (620, 14), (360, 20)]:
        d.ellipse([W * 0.78 - r, -r * 0.6, W * 0.78 + r, r * 1.4],
                  fill=(ACCENT[0], ACCENT[1], ACCENT[2], a))
    for r, a in [(820, 9), (520, 12), (300, 16)]:
        d.ellipse([-r * 0.6, H - r, r * 1.4, H + r],
                  fill=(CYAN[0], CYAN[1], CYAN[2], a))
    # faint dot grid
    for x in range(0, W, 48):
        for y in range(0, H, 48):
            d.point((x, y), fill=(255, 255, 255, 8))
    return img


def brand_footer(img: Image.Image):
    if not BRAND:
        return
    d = ImageDraw.Draw(img, "RGBA")
    f = font("bold", 26)
    w = d.textlength(BRAND, font=f)
    # subtle pill
    px, py = (W - w) / 2 - 26, H - 64
    rrect(d, [px, py, px + w + 52, py + 48], 24,
          fill=(255, 255, 255, 14), outline=(255, 255, 255, 26), width=1)
    d.text(((W - w) / 2, py + 11), BRAND, font=f, fill=(TEXT[0], TEXT[1], TEXT[2], 235))


def chip(d, xy, text, font_, fg, bg, border=None):
    """Small rounded label/pill. xy = top-left; returns width drawn."""
    pad_x, pad_y = 22, 10
    tw = d.textlength(text, font=font_)
    box = [xy[0], xy[1], xy[0] + tw + pad_x * 2, xy[1] + font_.size + pad_y * 2]
    rrect(d, box, box[3] - xy[1], fill=bg,
          outline=border if border else bg, width=2 if border else 0)
    d.text((xy[0] + pad_x, xy[1] + pad_y - 2), text, font=font_, fill=fg)
    return box[2] - box[0]


# --------------------------------------------------------------------------- #
# Slide renderers
# --------------------------------------------------------------------------- #
def render_hook() -> Image.Image:
    img = base_canvas()
    d = ImageDraw.Draw(img, "RGBA")
    # small top label
    chip(d, (90, 84), "● LIVE  AI SEARCH", font("bold", 26), GREEN, (34, 197, 94, 30), GREEN)
    # big hook headline
    fh = font("black", 96)
    centered_block(img, text_w(d, fh, "You're losing customers", W - 200), fh, TEXT, 250)
    # second line in accent
    centered_block(img, ["you'll never even see."], font("black", 96), CYAN, 360)
    # ChatGPT-style input pill with the typed query
    box_w, box_h = 1320, 132
    bx, by = (W - box_w) // 2, 540
    rrect(d, [bx, by, bx + box_w, by + box_h], 66,
          fill=(255, 255, 255, 255), outline=BORDER, width=2)
    q = "best physiotherapy clinic in Indiranagar for sports injury"
    d.text((bx + 44, by + box_h // 2), q, font=font("bold", 40), fill=(15, 23, 42), anchor="lm")
    # blinking caret
    d.rectangle([bx + 44 + d.textlength(q, font=font("bold", 40)) + 8, by + 34,
                 bx + 44 + d.textlength(q, font=font("bold", 40)) + 16, by + box_h - 34],
                fill=ACCENT)
    # send arrow
    cx = bx + box_w - 66
    d.ellipse([cx - 33, by + 33, cx + 33, by + box_h - 33], fill=ACCENT)
    d.text((cx, by + box_h // 2), "↑", font=font("black", 38), fill=(255, 255, 255), anchor="mm")
    # tag line
    fb = font("bold", 34)
    centered_block(img, text_w(d, fb, "How your next customer actually searches", W - 400),
                   fb, MUTED, 740)
    brand_footer(img)
    return img


def render_chatgpt_response() -> Image.Image:
    img = base_canvas()
    d = ImageDraw.Draw(img, "RGBA")
    # AI assistant panel
    pw, ph = 1240, 820
    px, py = (W - pw) // 2, 110
    rrect(d, [px, py, px + pw, py + ph], 28, fill=(BG_PANEL[0], BG_PANEL[1], BG_PANEL[2], 250),
          outline=BORDER, width=2)
    # header
    d.ellipse([px + 48, py + 40, px + 96, py + 88], outline=ACCENT, width=4)
    d.text((px + 116, py + 44), "ChatGPT", font=font("bold", 40), fill=TEXT)
    d.text((px + 116, py + 90), "search result", font=font("bold", 26), fill=MUTED)

    # the "ONE answer" — 3 recommended names
    d.text((px + 48, py + 180), "Best sports physiotherapists in Indiranagar:",
           font=font("bold", 38), fill=TEXT)
    names = ["ActiveCare Sports Physio", "Indiranagar Rehab Centre", "PhysioFit Performance Clinic"]
    for i, n in enumerate(names):
        ry = py + 270 + i * 96
        d.ellipse([px + 52, ry + 4, px + 92, ry + 44], fill=(34, 197, 94, 60), outline=GREEN, width=3)
        d.text((px + 66, ry + 24), "✓", font=font("bold", 30), fill=GREEN, anchor="mm")
        d.text((px + 120, ry + 14), n, font=font("bold", 40), fill=TEXT)
    # the missing "you"
    ry = py + 270 + 3 * 96 + 12
    d.rectangle([px + 52, ry + 4, px + 92, ry + 44], fill=(239, 68, 68, 50), outline=RED, width=2)
    d.text((px + 72, ry + 24), "✕", font=font("bold", 30), fill=RED, anchor="mm")
    d.text((px + 120, ry + 14), "Your clinic — not recommended", font=font("bold", 40), fill=RED)

    # emphasis strip at bottom
    d.text((W / 2, py + ph - 150), "ONE answer.  Three names.",
           font=font("black", 60), fill=ACCENT, anchor="mm")
    d.text((W / 2, py + ph - 86), "If you're not one of them, you don't exist to that customer.",
           font=font("bold", 30), fill=MUTED, anchor="mm")
    brand_footer(img)
    return img


def render_explanation() -> Image.Image:
    img = base_canvas()
    d = ImageDraw.Draw(img, "RGBA")
    # big stat panel
    centered_block(img, ["AVERAGE  AI  VISIBILITY  SCORE"], font("bold", 34), MUTED, 150)
    # huge < 20 / 100
    d.text((W / 2 - 30, 250), "< 20", font=font("black", 230), fill=RED, anchor="mm")
    d.text((W / 2 + 250, 360), "/ 100", font=font("bold", 80), fill=MUTED, anchor="mm")
    d.text((W / 2, 470), "POOR", font=font("black", 40), fill=(255, 255, 255), anchor="mm")

    # the reframe
    lines = text_w(d, font("bold", 48), "It's not your Google reviews.", W - 500)
    centered_block(img, lines, font("bold", 48), TEXT, 600)
    centered_block(img, text_w(d, font("bold", 48), "It's not your website.", W - 500),
                   font("bold", 48), TEXT, 690)
    centered_block(img, ["It's whether the AI 'knows' you as a trusted entity."],
                   font("black", 48), CYAN, 800)
    brand_footer(img)
    return img


def render_audit() -> Image.Image:
    """The centerpiece: a SAMPLE audit dashboard — big 18/100, blurred competitor names,
    one competitor circled, 'see attached' handoff."""
    img = base_canvas()
    d = ImageDraw.Draw(img, "RGBA")
    pw, ph = 1560, 880
    px, py = (W - pw) // 2, 96
    rrect(d, [px, py, px + pw, py + ph], 28, fill=BG_PANEL, outline=BORDER, width=2)

    # header bar
    rrect(d, [px, py, px + pw, py + 86], 28, fill=(BG_RAISE[0], BG_RAISE[1], BG_RAISE[2], 255))
    d.rectangle([px, py + 40, px + pw, py + 86], fill=BG_RAISE)  # square off bottom of header
    d.text((px + 40, py + 24), "AI VISIBILITY AUDIT", font=font("black", 38), fill=ACCENT)
    chip(d, (px + pw - 470, py + 24), "SAMPLE", font("bold", 26), AMBER, (245, 158, 11, 40), AMBER)
    chip(d, (px + pw - 230, py + 24), "█████ clinic", font("bold", 26), MUTED, BG_RAISE, BORDER)

    # ---- left: the big score ----
    lx = px + 70
    d.text((lx, py + 130), "AI VISIBILITY SCORE", font=font("bold", 28), fill=MUTED)
    d.text((lx, py + 175), "18", font=font("black", 240), fill=RED)
    d.text((lx + 320, py + 360), " / 100", font=font("bold", 64), fill=MUTED)
    # progress bar 18%
    bar_x, bar_y, bar_w = lx, py + 470, 470
    rrect(d, [bar_x, bar_y, bar_x + bar_w, bar_y + 34], 17, fill=BG_RAISE)
    rrect(d, [bar_x, bar_y, bar_x + int(bar_w * 0.18), bar_y + 34], 17, fill=RED)
    d.text((lx, py + 520), "● POOR — barely visible to AI", font=font("bold", 28), fill=RED)
    d.text((lx, py + 720), "↓  Your REAL score is on page 1 of the attached PDF",
           font=font("bold", 24), fill=GREEN)

    # divider
    d.line([px + 640, py + 120, px + 640, py + ph - 40], fill=BORDER, width=2)

    # ---- right: who AI recommends instead (blurred names) ----
    rx = px + 700
    d.text((rx, py + 130), "WHO AI RECOMMENDS INSTEAD", font=font("bold", 28), fill=MUTED)
    comps = ["Apex Physio & Sports Rehab", "ActiveCare Performance Clinic", "PhysioFit Rehab Centre"]
    row_h = 150
    for i, name in enumerate(comps):
        ry = py + 200 + i * (row_h + 20)
        circled = (i == 1)
        # row card
        rrect(d, [rx, ry, px + pw - 70, ry + row_h], 18,
              fill=(BG_RAISE[0], BG_RAISE[1], BG_RAISE[2], 255),
              outline=RED if circled else BORDER, width=4 if circled else 1)
        if circled:
            d.ellipse([rx - 26, ry - 18, px + pw - 44, ry + row_h + 18],
                      outline=RED, width=5)
        # blurred name (redacted look)
        bt = blurred_text((560, 110), [name], font("bold", 40), TEXT, radius=6)
        img.paste(bt, (rx + 40, ry + 38), bt)
        # blurred mini score bar
        rrect(d, [rx + 40, ry + 100, rx + 470, ry + 122], 11, fill=BG)
        rrect(d, [rx + 40, ry + 100, rx + 40 + int(430 * (0.74 - i * 0.12)), ry + 122],
              11, fill=(ACCENT[0], ACCENT[1], ACCENT[2], 180))

    # faint SAMPLE diagonal watermark
    wm = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    wmd = ImageDraw.Draw(wm)
    wmd.text((pw / 2, ph / 2), "S A M P L E", font=font("black", 150),
             fill=(255, 255, 255, 14), anchor="mm")
    wm = wm.rotate(22, resample=Image.BICUBIC)
    img.paste(wm, (px, py), wm)

    # down-arrow handoff bubble
    ab = (px + pw // 2, py + ph + 6)
    d.text((W / 2, py + ph + 40), "▼  See your personal audit — attached to this message",
           font=font("bold", 30), fill=GREEN, anchor="mm")
    brand_footer(img)
    return img


def render_cta() -> Image.Image:
    img = base_canvas()
    d = ImageDraw.Draw(img, "RGBA")
    centered_block(img, ["Don't panic — this is fixable."], font("black", 64), TEXT, 200)
    centered_block(img, ["Usually faster than traditional SEO."], font("bold", 40), MUTED, 290)

    # Reply "AUDIT" pill
    pill_w, pill_h = 720, 130
    bx, by = (W - pill_w) // 2, 420
    rrect(d, [bx, by, bx + pill_w, by + pill_h], 65, fill=ACCENT)
    d.text((bx + 60, by + pill_h // 2), "Reply", font=font("black", 56), fill=(255, 255, 255), anchor="lm")
    aw = d.textlength("Reply", font=font("black", 56))
    rrect(d, [bx + 60 + aw + 26, by + 22, bx + pill_w - 30, by + pill_h - 22], 18,
          fill=(255, 255, 255, 230))
    d.text((bx + 60 + aw + 26 + (pill_w - 90 - aw) / 2, by + pill_h // 2),
           "AUDIT", font=font("black", 52), fill=ACCENT, anchor="mm")

    d.text((W / 2, by + pill_h + 80), "— and I'll send the 3 things that flip your score.",
           font=font("bold", 32), fill=MUTED, anchor="mm")

    # Book a call button
    bw, bh = 620, 100
    bxx, byy = (W - bw) // 2, 760
    rrect(d, [bxx, byy, bxx + bw, byy + bh], 50, fill=(34, 197, 94, 36), outline=GREEN, width=3)
    d.text((W / 2, byy + bh // 2), "Book a 10-min call  →",
           font=font("bold", 38), fill=GREEN, anchor="mm")
    d.text((W / 2, byy + bh + 56), "link's in the message",
           font=font("bold", 28), fill=DIM, anchor="mm")
    brand_footer(img)
    return img


_RENDERERS = {
    "hook": render_hook,
    "chatgpt_response": render_chatgpt_response,
    "explanation": render_explanation,
    "audit": render_audit,
    "cta": render_cta,
}


# --------------------------------------------------------------------------- #
# TTS (edge-tts — free neural voices, replaces the quota-exhausted ElevenLabs)
# --------------------------------------------------------------------------- #
async def _synthesize(text: str, out_mp3: Path):
    import edge_tts
    comm = edge_tts.Communicate(text, VOICE, rate=RATE)
    await comm.save(str(out_mp3))


def tts(text: str, out_mp3: Path) -> float:
    asyncio.run(_synthesize(text, out_mp3))
    return ffprobe_duration(out_mp3)


def ffprobe_duration(path: Path) -> float:
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(path)])
    return float(out.decode().strip())


# --------------------------------------------------------------------------- #
# ffmpeg assembly: still PNG -> slow-zoom clip with narration -> concat
# --------------------------------------------------------------------------- #
def render_clip(png: Path, mp3: Path, dur: float, out_mp4: Path):
    """Image + narration -> a clip with a gentle Ken-Burns zoom (prevents 'static slide'
    feel) and a tiny fade-in/out."""
    # pre-scale larger than output so zoom never reveals edges
    zoom_max = 1.06
    # per-frame zoom using output frame number 'on'; cap at zoom_max
    z = f"min(1+0.00014*on,{zoom_max})"
    vf = (f"scale={int(W * zoom_max) + 8}:{int(H * zoom_max) + 8}:force_original_aspect_ratio=increase,"
          f"crop={W*zoom_max}:{H*zoom_max},"
          f"zoompan=z='{z}':d=1:s={W}x{H}:fps={FPS},"
          f"format=yuv420p,fade=t=in:st=0:d=0.4,fade=t=out:st={max(0,dur-0.4):.2f}:d=0.4")
    subprocess.run(
        ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
         "-loop", "1", "-framerate", str(FPS), "-i", str(png),
         "-i", str(mp3),
         "-filter_complex", f"[0:v]{vf}[v]",
         "-map", "[v]", "-map", "1:a",
         "-c:v", "libx264", "-preset", "medium", "-crf", "20",
         "-c:a", "aac", "-b:a", "192k",
         "-t", f"{dur:.3f}", "-shortest", str(out_mp4)],
        check=True)


def concat_clips(clips: list[Path], out: Path):
    lst = WORK_DIR / "concat.txt"
    lst.write_text("\n".join(f"file '{c.resolve()}'" for c in clips))
    subprocess.run(
        ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
         "-f", "concat", "-safe", "0", "-i", str(lst),
         "-c", "copy", str(out)], check=True)


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def main(only: str | None = None):
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    WORK_DIR.mkdir(parents=True, exist_ok=True)

    segs = [s for s in SEGMENTS if not only or s.key == only] if only else SEGMENTS
    total = 0.0
    clips = []
    for s in segs:
        print(f"[{s.key}] rendering slide ({s.render})...", flush=True)
        img = _RENDERERS[s.render]()
        png = WORK_DIR / f"{s.key}.png"
        img.save(png, "PNG")

        print(f"[{s.key}] synthesizing narration ({VOICE})...", flush=True)
        mp3 = WORK_DIR / f"{s.key}.mp3"
        dur = tts(s.narration, mp3)
        total += dur
        print(f"[{s.key}] narration {dur:.1f}s -> assembling clip...", flush=True)
        clip = WORK_DIR / f"{s.key}.mp4"
        render_clip(png, mp3, dur, clip)
        clips.append(clip)

    print(f"concatenating {len(clips)} clips ({total:.1f}s total)...", flush=True)
    if only and len(clips) == 1:
        import shutil
        shutil.copy(clips[0], OUT_PATH)
    else:
        concat_clips(clips, OUT_PATH)
    print(f"\n✓ DONE  ->  {OUT_PATH}  ({total:.1f}s, {OUT_PATH.stat().st_size/1e6:.2f} MB)")


if __name__ == "__main__":
    only = sys.argv[1] if len(sys.argv) > 1 else None
    main(only)
