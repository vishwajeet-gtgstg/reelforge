"""ffmpeg-based reel rendering + LUFS measurement + thumbnail extraction.

This machine's ffmpeg lacks libass/drawtext, so text overlays (hook/CTA/captions) are
rendered as transparent PNGs with Pillow (text_png.py) and composited via ffmpeg
`overlay` with per-window `enable`. When a libass-enabled ffmpeg is available, ass.py
offers a richer word-karaoke path (Phase 4.2).
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from reelforge.core.errors import NonRetriableError
from reelforge.core.logging import get_logger
from reelforge.render.text_png import find_font, make_karaoke_png, make_text_png

log = get_logger("reelforge.render")

_KARAOKE_WORD_CAP = 80  # beyond this many words, fall back to phrase-level captions


def _run(cmd: list[str]) -> tuple[int, str, str]:
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    return p.returncode, p.stdout, p.stderr


def _has_audio(path: Path) -> bool:
    try:
        out = subprocess.check_output(
            ["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries",
             "stream=codec_type", "-of", "csv=p=0", str(path)],
            stderr=subprocess.DEVNULL, timeout=30,
        )
        return b"audio" in out
    except Exception:  # noqa: BLE001
        return True


def _sanitize_text(text: str) -> str:
    return (text or "").replace("\\", " ").replace("%", " ").strip()


def measure_lufs(path: Path | str) -> float | None:
    try:
        _, _, err = _run([
            "ffmpeg", "-hide_banner", "-i", str(path),
            "-af", "loudnorm=I=-14:TP=-1:LRA=11:print_format=json",
            "-f", "null", "-",
        ])
        m = re.search(r"\{.*\}", err, re.S)
        return float(json.loads(m.group(0)).get("input_i")) if m else None
    except Exception:  # noqa: BLE001
        return None


def render_reel(
    *,
    source: Path | str,
    clip_start_ms: int,
    clip_end_ms: int,
    manifest: dict[str, Any],
    reframe: dict[str, float] | None,
    out_path: Path | str,
) -> Path:
    """Render one 9:16 reel: crop (reframe-aware) + overlay hook/CTA/captions + -14 LUFS."""
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    w = int(manifest.get("width", 1080))
    h = int(manifest.get("height", 1920))
    rf = reframe or {}
    cx = max(0.0, min(1.0, float(rf.get("crop_x", 0.5))))
    cy = max(0.0, min(1.0, float(rf.get("crop_y", 0.5))))
    start_s = max(0.0, clip_start_ms / 1000.0)
    dur_s = max(0.5, (clip_end_ms - clip_start_ms) / 1000.0)

    tmpdir = Path(tempfile.mkdtemp(prefix="rf_render_"))
    font = find_font()

    # Build overlay PNGs (hook, cta, one per caption phrase) + their time windows.
    overlays: list[tuple[Path, float, float]] = []
    hook = manifest.get("hook") or {}
    if hook.get("text"):
        hr = hook.get("ms_range") or [0, min(2500, int(dur_s * 1000))]
        p = tmpdir / "hook.png"
        make_text_png(text=_sanitize_text(hook["text"]).upper(), out_path=p, video_w=w, video_h=h,
                      y_anchor=0.10, fontsize=64, color=(255, 230, 0), font_path=font)
        overlays.append((p, max(0.0, hr[0] / 1000), min(dur_s, hr[1] / 1000)))
    cta = manifest.get("cta") or {}
    if cta.get("text"):
        cr = cta.get("ms_range") or [0, 0]
        p = tmpdir / "cta.png"
        make_text_png(text=_sanitize_text(cta["text"]).upper(), out_path=p, video_w=w, video_h=h,
                      y_anchor=0.92, fontsize=64, color=(60, 255, 120), font_path=font)
        overlays.append((p, max(0.0, cr[0] / 1000), min(dur_s, cr[1] / 1000)))
    # Captions: word-karaoke (phrase with active word highlighted) when short enough;
    # else phrase-level. One overlay per word / phrase.
    captions = manifest.get("captions", [])
    total_words = sum(len(c.get("words") or []) for c in captions)
    karaoke = 0 < total_words <= _KARAOKE_WORD_CAP and any(c.get("word_times") for c in captions)
    ki = 0
    for i, cap in enumerate(captions):
        words = cap.get("words") or cap.get("text", "").split()
        if not words:
            continue
        seg_s = max(0.0, cap.get("start_ms", 0) / 1000)
        seg_e = min(dur_s, max(seg_s + 0.3, cap.get("end_ms", seg_s + 1) / 1000))
        wt = cap.get("word_times") or []
        if karaoke:
            per = (seg_e - seg_s) / len(words)
            for j, _word in enumerate(words):
                if j < len(wt) and wt[j][1] > wt[j][0]:
                    ws, we = max(seg_s, wt[j][0] / 1000), min(seg_e, wt[j][1] / 1000)
                else:
                    ws, we = seg_s + j * per, seg_s + (j + 1) * per
                we = max(we, ws + 0.12)
                p = tmpdir / f"kw_{ki}.png"
                ki += 1
                # Single-word caption (NOT full phrase with highlight): one word per PNG,
                # large + centered. Eliminates caption overlap entirely.
                make_text_png(text=_sanitize_text(words[j]), out_path=p, video_w=w, video_h=h,
                              y_anchor=0.78, fontsize=54, color=(255, 255, 255), font_path=font,
                              stroke_width=5)
                overlays.append((p, ws, we))
        else:
            p = tmpdir / f"cap_{i}.png"
            make_text_png(text=_sanitize_text(" ".join(words)), out_path=p, video_w=w, video_h=h,
                          y_anchor=0.82, fontsize=46, color=(255, 255, 255), font_path=font,
                          stroke_width=5)
            overlays.append((p, seg_s, seg_e))

    # -filter_complex: blur-fill base (full scene visible + blurred bg), then overlays.
    # -ss seeks the source; -t is applied as an OUTPUT option below (putting it here as an input
    # option was ambiguous and let full-length sources through — e.g. a 180s trailer → 184s reel).
    inputs = ["-ss", f"{start_s:.3f}", "-i", str(source)]
    for p, _, _ in overlays:
        inputs += ["-i", str(p)]

    # Blur-fill: scale the source to FIT (entire frame visible) and lay it over a
    # blurred, slightly-darkened cover-scale of itself. Nothing is hard-cropped, so a 16:9
    # trailer reframed to 9:16 keeps ALL content/text visible (the standard Shorts/Reels look).
    fc = [
        "[0:v]split=2[bg][fg]",
        f"[bg]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},"
        f"boxblur=40:2,eq=brightness=-0.18:saturation=0.85[bgc]",
        f"[fg]scale={w}:{h}:force_original_aspect_ratio=decrease[fgc]",
        "[bgc][fgc]overlay=(W-w)/2:(H-h)/2[base]",
    ]
    prev = "base"
    for idx, (_, s, e) in enumerate(overlays, start=1):
        out_label = "v" if idx == len(overlays) else f"m{idx}"
        fc.append(
            f"[{prev}][{idx}:v]overlay=0:0:enable='between(t,{s:.2f},{e:.2f})'[{out_label}]"
        )
        prev = out_label
    video_label = prev if overlays else "base"

    # Progress bar: thin animated bar at the top that fills over the video duration.
    # The #1 retention hack for Shorts/Reels — viewers see how much is left.
    has_progress = manifest.get("visual_effects", {}).get("progress_bar", False)
    if has_progress:
        bar_label = "bar"
        fc.append(
            f"[{video_label}]drawbox=x=0:y=0:w='{w}*t/{dur_s:.2f}':h=8:"
            f"color=0xFFE600@0.9:t=fill[{bar_label}]"
        )
        video_label = bar_label

    cmd = ["ffmpeg", "-y", "-loglevel", "error", *inputs, "-filter_complex", ";".join(fc)]
    if _has_audio(Path(source)):
        fc_audio = f"[0:a]loudnorm=I=-14:TP=-1:LRA=11[aout]"
        cmd[-1] = ";".join(fc + [fc_audio])
        cmd += ["-map", f"[{video_label}]", "-map", "[aout]",
                "-t", f"{dur_s:.3f}",
                "-c:v", "libx264", "-profile:v", "high", "-level", "4.2",
                "-pix_fmt", "yuv420p", "-movflags", "+faststart",
                "-c:a", "aac", "-b:a", "128k", str(out)]
    else:
        cmd += ["-map", f"[{video_label}]",
                "-t", f"{dur_s:.3f}",
                "-c:v", "libx264", "-profile:v", "high", "-level", "4.2",
                "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out)]

    rc, _, err = _run(cmd)
    shutil.rmtree(tmpdir, ignore_errors=True)
    if rc != 0 or not out.exists():
        raise NonRetriableError(f"ffmpeg render failed (rc={rc}): {err[-1200:]}")
    log.info("render.reel_done", out=str(out), mb=round(out.stat().st_size / 1e6, 2),
             lufs=measure_lufs(out), overlays=len(overlays))
    return out


def make_thumbnail(*, reel_path: Path | str, out_path: Path | str, at_s: float = 1.0) -> Path:
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    rc, _, err = _run([
        "ffmpeg", "-y", "-loglevel", "error",
        "-ss", f"{max(0.0, at_s):.3f}", "-i", str(reel_path),
        "-frames:v", "1", "-q:v", "2", str(out),
    ])
    if rc != 0 or not out.exists():
        raise NonRetriableError(f"ffmpeg thumbnail failed (rc={rc}): {err[-800:]}")
    return out
