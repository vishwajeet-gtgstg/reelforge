"""Render text overlays (hook / CTA / captions) as full-frame transparent PNGs.

Needed because this machine's ffmpeg lacks drawtext/libass. We draw the text with
Pillow (TTF font, word-wrapped, centered) and rely on a thick black STROKE (outline)
for readability over any background — no backing box (the boxy look we removed).
ffmpeg `overlay`s each PNG during its time window.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

_FONT_CANDIDATES = [
    # Latin fonts first (Hinglish = Roman script; Arial Bold handles it perfectly).
    # Devanagari fonts cause DISTORTED text when applied to Latin/Hinglish characters.
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/Library/Fonts/Arial.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
]

# Devanagari fonts (only used when text contains Devanagari Unicode: हिन्दी)
_DEVANAGARI_FONTS = [
    "/System/Library/Fonts/Supplemental/DevanagariMT.ttc",
    "/System/Library/Fonts/Supplemental/DevanagariSangamMN.ttc",
]
_STROKE = (0, 0, 0)  # black outline for readability over any background


def find_font(text: str = "") -> str:
    """Pick a font. Uses Devanagari font ONLY when text contains Hindi script (हिन्दी);
    otherwise Arial Bold (handles Latin/Hinglish perfectly — Devanagari fonts distort Latin)."""
    if text and any("ऀ" <= c <= "ॿ" for c in text):
        for c in _DEVANAGARI_FONTS:
            if Path(c).exists():
                return c
    for c in _FONT_CANDIDATES:
        if Path(c).exists():
            return c
    return ""


def _font(font_path: str, fontsize: int):
    try:
        return ImageFont.truetype(font_path, fontsize) if font_path else ImageFont.load_default()
    except Exception:  # noqa: BLE001
        return ImageFont.load_default()


def _wrap(draw: ImageDraw.ImageDraw, text: str, font, max_w: int) -> list[str]:
    words = text.split()
    lines, cur = [], ""
    for w in words:
        trial = f"{cur} {w}".strip()
        if draw.textlength(trial, font=font) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines or [" "]


def make_text_png(
    *, text: str, out_path: Path | str, video_w: int = 1080, video_h: int = 1920,
    y_anchor: float, fontsize: int, color: tuple[int, int, int] = (255, 255, 255),
    font_path: str = "", max_width_ratio: float = 0.86, stroke_width: int = 6,
) -> Path:
    """Draw centered, wrapped, OUTLINED text at vertical position ``y_anchor`` (0=top,1=bottom)."""
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGBA", (video_w, video_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    font = _font(font_path, fontsize)

    lines = _wrap(draw, text, font, int(video_w * max_width_ratio))
    line_h = fontsize + 14
    top = int(video_h * y_anchor) - (line_h * len(lines)) // 2

    for i, ln in enumerate(lines):
        w = draw.textlength(ln, font=font)
        draw.text((video_w // 2 - w / 2, top + i * line_h), ln, font=font, fill=color,
                  stroke_width=stroke_width, stroke_fill=_STROKE)
    img.save(out)
    return out


def make_karaoke_png(
    *, words: list[str], highlight_index: int, out_path: Path | str,
    video_w: int = 1080, video_h: int = 1920, y_anchor: float = 0.80,
    fontsize: int = 60, font_path: str = "", max_width_ratio: float = 0.86,
    highlight: tuple[int, int, int] = (255, 230, 0),
    base: tuple[int, int, int] = (255, 255, 255), stroke_width: int = 6,
) -> Path:
    """Render the phrase with ``words[highlight_index]`` highlighted, OUTLINED (no box)."""
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGBA", (video_w, video_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    font = _font(font_path, fontsize)
    space_w = draw.textlength(" ", font=font)

    # Wrap into lines, tracking each word's original index.
    lines: list[list[tuple[int, str]]] = []
    cur: list[tuple[int, str]] = []
    for i, w in enumerate(words):
        trial = cur + [(i, w)]
        if draw.textlength(" ".join(t[1] for t in trial), font=font) <= int(video_w * max_width_ratio) or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = [(i, w)]
    if cur:
        lines.append(cur)

    line_h = fontsize + 14
    top = int(video_h * y_anchor) - (line_h * len(lines)) // 2

    for li, ln in enumerate(lines):
        line_w = draw.textlength(" ".join(t[1] for t in ln), font=font)
        x = video_w // 2 - line_w / 2
        for idx, word in ln:
            color = highlight if idx == highlight_index else base
            draw.text((x, top + li * line_h), word, font=font, fill=color,
                      stroke_width=stroke_width, stroke_fill=_STROKE)
            x += draw.textlength(word, font=font) + space_w
    img.save(out)
    return out
