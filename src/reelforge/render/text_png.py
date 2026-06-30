"""Render text overlays (hook / CTA / captions) as full-frame transparent PNGs.

Needed because this machine's ffmpeg lacks drawtext/libass. We draw the text with
Pillow (TTF font, word-wrapped, centered, with a translucent backing for readability)
onto a 1080x1920 RGBA image, then ffmpeg `overlay`s each PNG during its time window.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

_FONT_CANDIDATES = [
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/Library/Fonts/Arial.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
]


def find_font() -> str:
    for c in _FONT_CANDIDATES:
        if Path(c).exists():
            return c
    return ""  # Pillow falls back to the default bitmap font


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
    font_path: str = "", max_width_ratio: float = 0.86,
) -> Path:
    """Draw centered, wrapped text at vertical position ``y_anchor`` (0=top,1=bottom)."""
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGBA", (video_w, video_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype(font_path, fontsize) if font_path else ImageFont.load_default()
    except Exception:  # noqa: BLE001
        font = ImageFont.load_default()

    max_w = int(video_w * max_width_ratio)
    lines = _wrap(draw, text, font, max_w)
    line_h = fontsize + 14
    block_h = line_h * len(lines)
    top = int(video_h * y_anchor) - block_h // 2

    # Translucent backing behind the text block for readability over any video.
    pad_x, pad_y = 40, 24
    bbox_w = max(int(draw.textlength(ln, font=font)) for ln in lines)
    box = (
        video_w // 2 - bbox_w // 2 - pad_x, top - pad_y,
        video_w // 2 + bbox_w // 2 + pad_x, top + block_h + pad_y,
    )
    draw.rounded_rectangle(box, radius=24, fill=(0, 0, 0, 150))

    for i, ln in enumerate(lines):
        w = draw.textlength(ln, font=font)
        draw.text((video_w // 2 - w / 2, top + i * line_h), ln, font=font, fill=(*color, 255))

    img.save(out)
    return out


def make_karaoke_png(
    *, words: list[str], highlight_index: int, out_path: Path | str,
    video_w: int = 1080, video_h: int = 1920, y_anchor: float = 0.80,
    fontsize: int = 60, font_path: str = "", max_width_ratio: float = 0.86,
    highlight: tuple[int, int, int] = (255, 230, 0),
    base: tuple[int, int, int] = (255, 255, 255),
) -> Path:
    """Render the phrase with ``words[highlight_index]`` highlighted (word-karaoke)."""
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGBA", (video_w, video_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype(font_path, fontsize) if font_path else ImageFont.load_default()
    except Exception:  # noqa: BLE001
        font = ImageFont.load_default()

    space_w = draw.textlength(" ", font=font)
    max_w = int(video_w * max_width_ratio)
    # Wrap into lines, tracking each word's original index.
    lines: list[list[tuple[int, str]]] = []
    cur: list[tuple[int, str]] = []
    for i, w in enumerate(words):
        trial = cur + [(i, w)]
        if draw.textlength(" ".join(t[1] for t in trial), font=font) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = [(i, w)]
    if cur:
        lines.append(cur)

    line_h = fontsize + 14
    block_h = line_h * len(lines)
    top = int(video_h * y_anchor) - block_h // 2

    bbox_w = max(draw.textlength(" ".join(t[1] for t in ln), font=font) for ln in lines) if lines else 0
    pad_x, pad_y = 40, 24
    draw.rounded_rectangle(
        (video_w // 2 - bbox_w // 2 - pad_x, top - pad_y,
         video_w // 2 + bbox_w // 2 + pad_x, top + block_h + pad_y),
        radius=24, fill=(0, 0, 0, 150),
    )

    for li, ln in enumerate(lines):
        line_w = draw.textlength(" ".join(t[1] for t in ln), font=font)
        x = video_w // 2 - line_w / 2
        for idx, word in ln:
            ww = draw.textlength(word, font=font)
            color = (*highlight, 255) if idx == highlight_index else (*base, 255)
            draw.text((x, top + li * line_h), word, font=font, fill=color)
            x += ww + space_w

    img.save(out)
    return out
