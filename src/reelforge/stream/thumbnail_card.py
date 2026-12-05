"""Styled thumbnail: peak frame + bottom gradient + hook text card (PIL)."""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

from reelforge.core.logging import get_logger
from reelforge.render.text_png import find_font, make_text_png

log = get_logger("reelforge.stream.thumbnail")


def make_styled_thumbnail(reel_path: Path | str, out_path: Path | str,
                          hook_text: str, at_s: float = 1.0) -> Path:
    reel, out = Path(reel_path), Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmpdir = Path(tempfile.mkdtemp(prefix="rf_thumb_"))

    frame = tmpdir / "frame.png"
    rc = subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{max(0.0, at_s):.3f}",
         "-i", str(reel), "-frames:v", "1", str(frame)],
        capture_output=True, text=True, timeout=120,
    ).returncode
    if rc != 0 or not frame.exists():
        raise RuntimeError(f"thumbnail frame extract failed rc={rc}")

    base = Image.open(frame).convert("RGBA")
    w, h = base.size

    # Bottom-third gradient for text legibility.
    grad = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(grad)
    y0 = int(h * 0.58)
    for y in range(y0, h):
        alpha = int(200 * (y - y0) / max(1, h - y0))
        d.line([(0, y), (w, y)], fill=(0, 0, 0, alpha))
    base = Image.alpha_composite(base, grad)

    # Hook text card (yellow, stroked) via the repo's PNG text renderer.
    text_png = tmpdir / "text.png"
    make_text_png(
        text=(hook_text or "").upper()[:60], out_path=text_png,
        video_w=w, video_h=h, y_anchor=0.72, fontsize=88,
        color=(255, 230, 0), font_path=find_font(), stroke_width=8,
    )
    base = Image.alpha_composite(base, Image.open(text_png).convert("RGBA"))

    base.convert("RGB").save(out, quality=92)
    log.info("thumbnail.done", out=str(out))
    return out
