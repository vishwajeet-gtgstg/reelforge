"""Build an ASS (Advanced SubStation) subtitle file for burning into the reel.

One ASS file carries three layers:
  - Hook   (top-center, yellow)    — the first-line hook, shown during the hook window
  - Caption(bottom-center, white)  — word-karaoke per transcript segment
  - CTA    (bottom-center, green)  — call-to-action, shown during the cta window

Word karaoke uses ASS \\k tags (centiseconds) so each word highlights in sequence
within its segment's Dialogue line — the "viral" caption style. libass (ffmpeg's
`ass=` filter) renders it; colours are &HAABBGGRR.
"""

from __future__ import annotations

from typing import Any

# ASS colour helper: &H<alpha><bb><gg><rr>
_WHITE = "&H00FFFFFF"
_BLACK = "&H00000008"  # near-black outline
_YELLOW = "&H0000FFFF"
_GREEN = "&H0000FF00"

_HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
ScaledBorderAndShadow: yes
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Caption,Arial Bold,{cap_size},{white},{white},{black},1,0,1,8,2,2,140,140,180,1
Style: Hook,Arial Bold,{hook_size},{yellow},{yellow},{black},1,0,1,8,2,2,8,140,140,140,1
Style: CTA,Arial Bold,{cta_size},{green},{green},{black},1,0,1,8,2,2,2,140,140,90,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def _fmt_time(ms: int) -> str:
    """ms -> HH:MM:SS.cc (ASS time)."""
    if ms < 0:
        ms = 0
    cs = (ms % 1000) // 10
    s = (ms // 1000) % 60
    m = (ms // 60000) % 60
    h = ms // 3600000
    return f"{h:d}:{m:02d}:{s:02d}.{cs:02d}"


def _esc(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}").replace("\n", " ")


def build_ass(
    *,
    captions: list[dict[str, Any]],
    hook: dict[str, Any] | None,
    cta: dict[str, Any] | None,
    video_w: int = 1080,
    video_h: int = 1920,
    base_ms: int = 0,
) -> str:
    """Return ASS subtitle text. ``base_ms`` subtracts the clip start so times are reel-local."""
    out = _HEADER.format(
        w=video_w, h=video_h,
        cap_size=max(48, video_w // 16), hook_size=max(56, video_w // 13),
        cta_size=max(44, video_w // 18),
        white=_WHITE, black=_BLACK, yellow=_YELLOW, green=_GREEN,
    )

    lines: list[str] = []

    # Hook line (top), shown during its window.
    if hook and hook.get("text"):
        hs = max(0, (hook.get("ms_range") or [0, 2500])[0] - base_ms)
        he = max(0, (hook.get("ms_range") or [0, 2500])[1] - base_ms)
        if he > hs:
            lines.append(
                f"Dialogue: 0,{_fmt_time(hs)},{_fmt_time(he)},Hook,,0,0,0,,{_esc(hook['text'].upper())}"
            )

    # CTA line (bottom), shown during its window.
    if cta and cta.get("text"):
        cs = max(0, (cta.get("ms_range") or [0, 0])[0] - base_ms)
        ce = max(0, (cta.get("ms_range") or [0, 0])[1] - base_ms)
        if ce > cs:
            lines.append(
                f"Dialogue: 0,{_fmt_time(cs)},{_fmt_time(ce)},CTA,,0,0,0,,{_esc(cta['text'].upper())}"
            )

    # Word-karaoke captions, one Dialogue per caption (segment).
    for cap in captions:
        s = max(0, cap.get("start_ms", 0) - base_ms)
        e = max(s + 1, cap.get("end_ms", s + 1) - base_ms)
        words = cap.get("words") or cap.get("text", "").split()
        if not words:
            continue
        total = max(1, e - s)
        per = total / len(words)  # even split if no per-word timing
        kparts = []
        for i, w in enumerate(words):
            # use word timing if the caption carries start/end per word, else even split
            dur_ms = per
            wl = cap.get("word_times")  # optional [[start_ms,end_ms],...]
            if wl and i < len(wl):
                dur_ms = max(50, wl[i][1] - wl[i][0])
            k = max(1, int(round(dur_ms / 10)))  # centiseconds
            kparts.append(f"{{\\k{k}}}{_esc(w)}")
        lines.append(
            f"Dialogue: 0,{_fmt_time(s)},{_fmt_time(e)},Caption,,0,0,0,,{' '.join(kparts)}"
        )

    out += "\n".join(lines)
    return out
