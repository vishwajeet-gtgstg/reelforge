"""Movie analyzer: watches a full movie → finds emotional peaks → writes a 30s narration.

Step 1: Transcribe the full movie (faster-whisper ASR — already exists)
Step 2: LLM ranks scenes by emotional impact → picks the top 5-6 moments
Step 3: LLM writes a 30-second Hinglish narration that connects those moments
Step 4: Returns: cut timestamps + narration script → ready for ffmpeg cutting + TTS

This is the "movie in 30 seconds" engine. The AI voiceover makes it transformative
(fair use) AND engaging (someone explaining WHY each scene matters).
"""

from __future__ import annotations

from reelforge.core.logging import get_logger
from reelforge.core.types import Transcript

log = get_logger("reelforge.generate.movie_analyzer")

# Prompt for the LLM: "watch" the transcript, find emotional peaks, write narration
_ANALYSIS_PROMPT = """You are an expert film editor who creates viral 30-second movie recaps in HINGLISH.

You will receive the FULL transcript of a movie (with timestamps). Your job:

1. Identify the 5-6 MOST EMOTIONAL and STORY-DEFINING moments (not random scenes).
   Think: the moment that makes you cry, the twist, the climax, the sacrifice, the reunion.
   Each moment should connect to the next to tell the COMPLETE story arc in 30 seconds.

2. For each moment, provide:
   - start_time and end_time (from the transcript timestamps)
   - why it matters (one line)
   - the narration text for this moment (in HINGLISH — Hindi written in Roman script)

3. The narration should flow as ONE continuous story:
   - Open with a HOOK ("Is movie ka ending kabhi nahi bhoologe...")
   - Each moment connects to the next
   - End with an emotional punch + CTA

Return ONLY JSON:
{
  "hook": "opening hook line",
  "moments": [
    {
      "start_s": 1234.5,
      "end_s": 1240.0,
      "narration": "Yeh scene mein hero ka sabse bada sacrifice hai...",
      "emotion": "sacrifice"
    }
  ],
  "cta": "Follow for more movie recaps!"
}

The total narration should be ~30 seconds when spoken (~70-80 words total).
Keep each moment's narration to 10-15 words MAX.
Write in natural HINGLISH like an Indian creator would speak.
"""


class MovieAnalyzer:
    """Analyzes a full movie → finds emotional peaks → writes 30s narration."""

    def analyze(self, ctx, transcript: Transcript, mood: str = "sad",
                target_duration_s: float = 30.0) -> dict:
        """Returns a movie analysis: cut points + Hinglish narration per moment."""
        from reelforge.providers.base import Capability

        llm = ctx.registry.get(Capability.LLM)
        if llm.meta.name == "dryrun":
            return self._heuristic_analysis(transcript, mood, target_duration_s)

        # Build a compact transcript summary for the LLM (too long for full transcript)
        summary = self._summarize_transcript(transcript)
        mood_instruction = f"\n\nMood: {mood}. Focus on {mood} moments."

        try:
            result = llm.complete_json(
                "You are an expert film editor creating viral 30-second movie recaps in HINGLISH. "
                "Analyze the movie transcript and find the most emotional moments. Return ONLY JSON.",
                f"Movie transcript summary:\n{summary}\n{mood_instruction}\n\n"
                f"Target duration: {target_duration_s}s. "
                f"Find 5-6 moments + write Hinglish narration for each.\n\n"
                f'Return JSON: {{"hook": "...", "moments": [{{"start_s": 0, "end_s": 0, '
                f'"narration": "...", "emotion": "..."}}], "cta": "..."}}',
                json_schema={
                    "type": "object",
                    "properties": {
                        "hook": {"type": "string"},
                        "moments": {"type": "array", "items": {"type": "object",
                            "properties": {
                                "start_s": {"type": "number"},
                                "end_s": {"type": "number"},
                                "narration": {"type": "string"},
                                "emotion": {"type": "string"},
                            }}},
                        "cta": {"type": "string"},
                    },
                },
            )
            result = self._ground_moments(result, transcript)
            log.info("movie.analyzed", moments=len(result.get("moments", [])),
                     hook=result.get("hook", "")[:50])
            return result
        except Exception as e:  # noqa: BLE001
            log.warning("movie.llm_failed", error=str(e), fallback="heuristic")
            return self._heuristic_analysis(transcript, mood, target_duration_s)

    def _ground_moments(self, result: dict, transcript: Transcript) -> dict:
        """Snap the LLM's moment timestamps to valid, spread positions over the video.

        The LLM often hallucinates near-zero or identical timestamps (e.g. [0s-0s], [1s-1s]).
        We KEEP its narration but ground the cut points so each moment lands on a real,
        distinct part of the video — otherwise every clip cuts from the first second.
        """
        segs = transcript.segments
        if not segs:
            return result
        duration = (segs[-1].end_ms or segs[-1].start_ms) / 1000.0
        moments = result.get("moments", [])
        n = len(moments)
        if not n or duration <= 1:
            return result

        degenerate = any(
            (float(m.get("end_s", 0)) - float(m.get("start_s", 0))) < 0.5
            for m in moments
        )
        if degenerate:
            clip_len = min(3.0, max(1.0, duration / n))
            for i, m in enumerate(moments):
                start = duration * i / n
                m["start_s"] = round(start, 1)
                m["end_s"] = round(min(start + clip_len, duration), 1)
        else:
            for m in moments:
                s = max(0.0, min(float(m.get("start_s", 0)), duration - 1))
                e = max(s + 1.0, min(float(m.get("end_s", s + 3)), duration))
                m["start_s"], m["end_s"] = round(s, 1), round(e, 1)
        return result

    def _summarize_transcript(self, transcript: Transcript, max_segments: int = 40) -> str:
        """Compact the transcript into a summary the LLM can process (not the full thing)."""
        segs = transcript.segments
        if not segs:
            return "(empty transcript)"
        # Evenly sample segments across the movie (don't send all 500+)
        step = max(1, len(segs) // max_segments)
        sampled = segs[::step][:max_segments]
        lines = []
        for s in sampled:
            t = f"{int(s.start_ms // 1000 // 60)}:{int(s.start_ms // 1000 % 60):02d}"
            lines.append(f"[{t}] {s.text}")
        return "\n".join(lines)

    def _heuristic_analysis(self, transcript: Transcript, mood: str,
                           target_duration_s: float) -> dict:
        """Fallback: pick evenly-spaced segments as 'emotional moments'."""
        segs = transcript.segments
        if not segs:
            return {"hook": "Is movie ki kahani...", "moments": [], "cta": "Follow karo!"}

        n_moments = 5
        moment_duration = 4.0  # seconds per clip
        total = len(segs)
        mood_hooks = {
            "sad": "Is movie ka ending dekh ke rona pakka hai...",
            "motivational": "Yeh movie dekh ke aap bhi utna hi strong ban jaoge...",
            "romantic": "Is love story ka ending dil cheer dega...",
            "energetic": "Is movie ka action sequence dekh ke blood pump hoga...",
        }
        mood_ctas = {
            "sad": "Follow karo for more emotional recaps!",
            "motivational": "Follow karo for more motivational movies!",
            "romantic": "Follow karo for more love stories!",
            "energetic": "Follow karo for more action recaps!",
        }

        moments = []
        for i in range(n_moments):
            idx = int(total * (i + 0.5) / n_moments)
            seg = segs[min(idx, total - 1)]
            start_s = seg.start_ms / 1000
            end_s = min(start_s + moment_duration, (seg.end_ms or (seg.start_ms + 4000)) / 1000)
            narration = f"Scene {i+1}: {seg.text[:60]}..."
            moments.append({
                "start_s": round(start_s, 1),
                "end_s": round(end_s, 1),
                "narration": narration,
                "emotion": mood,
            })

        return {
            "hook": mood_hooks.get(mood, "Is movie ki kahani..."),
            "moments": moments,
            "cta": mood_ctas.get(mood, "Follow karo for more!"),
        }
