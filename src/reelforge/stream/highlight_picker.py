"""Deterministic gaming highlight scorer.

Combines the RMS energy curve + emphasis spikes, hype-lexicon hits over the
transcript, a laughter proxy, and live /clip markers into ranked 20-45s windows.
No LLM here — deterministic and explainable; the LLM only rewrites titles later.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from reelforge.core.logging import get_logger
from reelforge.core.types import TranscriptSegment

log = get_logger("reelforge.stream.picker")

# Single words AND short phrases (substring-counted, case-insensitive).
_HYPE_LEXICON = [
    "no way", "wtf", "bro", "insane", "clutched", "dead", "oh my god", "omg",
    "let's go", "lets go", "gg", "cracked", "run", "chase", "cop", "cops", "police",
    "mission failed", "he's right there", "she's right there", "what was that",
    "bhaag", "mara", "gaya", "yaar", "kya", "mast", "maza", "goli", "phod", "ambush",
]


@dataclass
class HighlightClip:
    start_ms: int
    end_ms: int
    score: float
    why: list[str] = field(default_factory=list)
    title_hint: str = ""
    from_marker: bool = False


def _window_energy(energy: list[float], start_ms: int, end_ms: int, total_ms: int) -> float:
    if not energy or total_ms <= 0:
        return 0.0
    step = total_ms / len(energy)
    lo, hi = int(start_ms / step), max(int(end_ms / step), int(start_ms / step) + 1)
    vals = energy[lo:hi]
    return sum(vals) / max(1, len(vals)) if vals else 0.0


def _text_in_window(segments: list[TranscriptSegment], start_ms: int, end_ms: int) -> str:
    return " ".join(
        s.text for s in segments
        if s.start_ms < end_ms and s.end_ms > start_ms and s.text
    )


def _hype_hits(text_lower: str) -> int:
    return sum(text_lower.count(k) for k in _HYPE_LEXICON)


def _sentences(text: str) -> list[str]:
    out, buf = [], []
    for ch in text:
        buf.append(ch)
        if ch in ".!?…\n" and len("".join(buf).split()) >= 3:
            out.append("".join(buf).strip())
            buf = []
    if buf:
        tail = "".join(buf).strip()
        if len(tail.split()) >= 3:
            out.append(tail)
    return out


def _title_hint(window_text: str) -> str:
    sents = _sentences(window_text) or [window_text]
    best = max(sents, key=lambda s: _hype_hits(s.lower()) * 10 + len(s.split()))
    words = best.split()
    return " ".join(words[:8])[:80]


def _laundry_bonus(words_ms: list[tuple[int, int]], spikes_ms: list[int]) -> float:
    """>=1.5s word-gap containing >=2 energy spikes ≈ laughter/reaction burst."""
    for (ws, we), (ns, _) in zip(words_ms, words_ms[1:]):
        if ns - we >= 1500:
            inside = sum(1 for t in spikes_ms if we <= t < ns)
            if inside >= 2:
                return 0.15
    return 0.0


def pick_highlights(*, segments: list[TranscriptSegment], energy: list[float],
                    emphasis_ms: list[int], duration_ms: int,
                    markers_ms: list[int] | None = None,
                    target_min_s: int = 20, target_max_s: int = 45,
                    max_clips: int = 5) -> list[HighlightClip]:
    markers_ms = sorted(markers_ms or [])
    total_ms = max(duration_ms, 1000)
    words_ms = [(w.start_ms, w.end_ms) for s in segments for w in (s.words or [])]
    spikes = sorted(emphasis_ms or [])

    cands: list[HighlightClip] = []
    for length_s in range(target_min_s, target_max_s + 1, 5):
        length_ms = length_s * 1000
        for start_ms in range(0, max(1, total_ms - length_ms) + 1, 5000):
            end_ms = start_ms + length_ms
            e = _window_energy(energy, start_ms, end_ms, total_ms)
            w_spikes = [t for t in spikes if start_ms <= t < end_ms]
            spike_norm = min(1.0, (len(w_spikes) / max(1, length_s)) / 0.25)
            text = _text_in_window(segments, start_ms, end_ms)
            hits = _hype_hits(text.lower()) if text else 0
            hype = min(1.0, hits / 12.0)
            w_words = [(ws, we) for ws, we in words_ms if start_ms <= ws < end_ms]
            laugh = _laundry_bonus(w_words, w_spikes)
            marker_hit = any(start_ms <= m < end_ms for m in markers_ms)
            score = min(1.0, 0.35 * e + 0.35 * spike_norm + 0.30 * hype + laugh)
            if marker_hit:
                score = max(score, 0.95)
            why = [f"energy {e:.2f}", f"{len(w_spikes)} energy spikes"]
            if hits:
                why.append(f"{hits} hype-word hits")
            if laugh:
                why.append("laughter/reaction burst")
            if marker_hit:
                why.append("LIVE /clip marker")
            cands.append(HighlightClip(
                start_ms=start_ms, end_ms=end_ms, score=round(score, 4),
                why=why, title_hint=_title_hint(text), from_marker=marker_hit,
            ))

    cands.sort(key=lambda c: (-c.score, c.start_ms))
    accepted: list[HighlightClip] = []
    for c in cands:
        ok = True
        for a in accepted:
            ov = min(c.end_ms, a.end_ms) - max(c.start_ms, a.start_ms)
            if ov > 0.3 * min(c.end_ms - c.start_ms, a.end_ms - a.start_ms):
                ok = False
                break
            gap = max(c.start_ms - a.end_ms, a.start_ms - c.end_ms)
            if gap < 20_000:
                ok = False
                break
        if ok:
            accepted.append(c)
        if len(accepted) >= max_clips:
            break

    # Snap to word boundaries for clean captions (keep within target bounds ±2s).
    for c in accepted:
        w_in = [(ws, we) for ws, we in words_ms if c.start_ms - 2000 <= ws < c.end_ms + 2000]
        if w_in:
            new_start = max(c.start_ms - 2000, w_in[0][0])
            new_end = min(c.end_ms + 2000, w_in[-1][1])
            if (target_min_s - 2) * 1000 <= (new_end - new_start) <= (target_max_s + 5) * 1000:
                c.start_ms, c.end_ms = int(new_start), int(new_end)

    log.info("picker.done", candidates=len(cands), picked=len(accepted),
             scores=[round(c.score, 2) for c in accepted])
    return accepted
