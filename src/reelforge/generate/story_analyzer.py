"""StoryAnalyzer: ASR → LLM identifies STORY ARC clips (not random timestamps).

THE key difference from heuristic: the LLM reads the transcript and picks clips based on
STORY ROLE — setup → conflict → climax → resolution — not even spacing. The clips TELL
A STORY that connects emotionally. Each clip has a narration line in Hinglish.

Needs: faster-whisper (ASR) + Ollama/Groq (LLM). Falls back to heuristic if LLM offline.
"""

from __future__ import annotations

from reelforge.core.logging import get_logger
from reelforge.core.types import Transcript

log = get_logger("reelforge.generate.story_analyzer")

_STORY_ARC_PROMPT = """You are an expert film editor who creates viral emotional reels.

You will receive a movie transcript with timestamps. Find 3-4 clips that tell a COMPLETE
EMOTIONAL STORY when put together. The clips MUST follow a story arc:

1. SETUP: The moment where we meet the characters / the situation begins (creates empathy)
2. CONFLICT: The problem / fight / breakup / betrayal (creates tension)
3. CLIMAX: The peak emotional moment — sacrifice / tears / realization (creates catharsis)
4. RESOLUTION (optional): The aftermath — acceptance / peace / moving on (creates closure)

CRITICAL RULES:
- Each clip MUST be 3-5 seconds long
- The clips MUST flow into each other narratively (not random moments)
- Write Hinglish narration for each clip that CONNECTS to the next:
  "Pehle dekho kaise dono milte hain..." → "Phir sab bigad gaya..." → "Aakhir mein..."

Return ONLY JSON:
{
  "hook": "Opening hook line (makes viewer stop scrolling)",
  "clips": [
    {"start_s": 12.5, "end_s": 16.0, "story_role": "setup", "narration": "Hinglish line", "emotion": "hope"},
    {"start_s": 145.0, "end_s": 148.5, "story_role": "conflict", "narration": "Hinglish line", "emotion": "anger"},
    {"start_s": 320.0, "end_s": 324.0, "story_role": "climax", "narration": "Hinglish line", "emotion": "tears"}
  ],
  "cta": "Follow for more emotional reels"
}
"""


class StoryAnalyzer:
    """ASR + LLM → meaningful story-arc clips (not random timestamps)."""

    def analyze(self, ctx, movie_path: str, mood: str = "sad",
                target_duration_s: float = 20.0) -> dict:
        """Transcribe → LLM story arc → meaningful clips with narration."""
        # Step 1: Transcribe
        from reelforge.providers.base import Capability
        from reelforge.data.store import get_asset_store

        store = get_asset_store()
        movie_ref = store.put(movie_path, tenant_id=ctx.tenant_id,
                              kind="video", mime="video/mp4", original_name="movie.mp4")
        asr = ctx.registry.get(Capability.ASR)
        transcript = asr.transcribe(movie_ref, lang_hint="hi")
        log.info("story.transcribed", segments=len(transcript.segments),
                 langs=transcript.detected_langs)

        # Step 2: LLM story arc analysis
        llm = ctx.registry.get(Capability.LLM)
        if llm.meta.name == "dryrun":
            log.warning("story.no_llm", hint="Install Ollama or Groq for meaningful clips")
            return self._heuristic(transcript, mood, target_duration_s)

        # Build a compact transcript summary for the LLM
        summary = self._summarize(transcript)
        mood_hint = f"\nMood target: {mood} (sad = focus on heartbreak/loss; motivational = focus on struggle/victory)"

        try:
            result = llm.complete_json(
                _STORY_ARC_PROMPT,
                f"Movie transcript:\n{summary}\n{mood_hint}\n\n"
                f"Target total duration: {target_duration_s}s. Find 3-4 clips that tell a story.",
                json_schema={
                    "type": "object",
                    "properties": {
                        "hook": {"type": "string"},
                        "clips": {"type": "array", "items": {"type": "object",
                            "properties": {
                                "start_s": {"type": "number"},
                                "end_s": {"type": "number"},
                                "story_role": {"type": "string"},
                                "narration": {"type": "string"},
                                "emotion": {"type": "string"},
                            }}},
                        "cta": {"type": "string"},
                    },
                },
            )
            clips = result.get("clips", [])
            log.info("story.analyzed", clips=len(clips), hook=result.get("hook", "")[:50])
            for i, c in enumerate(clips):
                log.info("story.clip", role=c.get("story_role"),
                         time=f"{c.get('start_s', 0):.0f}s-{c.get('end_s', 0):.0f}s",
                         narration=c.get("narration", "")[:50])
            return result
        except Exception as e:
            log.warning("story.llm_failed", error=str(e), fallback="heuristic")
            return self._heuristic(transcript, mood, target_duration_s)

    def _summarize(self, transcript: Transcript, max_lines: int = 60) -> str:
        """Compact transcript for the LLM (not all 500 segments)."""
        segs = transcript.segments
        if not segs:
            return "(empty)"
        step = max(1, len(segs) // max_lines)
        lines = []
        for s in segs[::step][:max_lines]:
            t = f"{int(s.start_ms // 60000)}:{int(s.start_ms // 1000 % 60):02d}"
            lines.append(f"[{t}] {s.text}")
        return "\n".join(lines)

    def _heuristic(self, transcript: Transcript, mood: str, target_s: float) -> dict:
        """Fallback: pick evenly spaced moments (NOT meaningful, but doesn't crash)."""
        segs = transcript.segments
        if not segs:
            return {"hook": "...", "clips": [], "cta": "Follow for more"}
        roles = ["setup", "conflict", "climax", "resolution"]
        moments = []
        for i in range(min(4, len(segs))):
            idx = int(len(segs) * (i + 0.5) / min(4, len(segs)))
            seg = segs[min(idx, len(segs) - 1)]
            start = seg.start_ms / 1000
            end = min(start + 4, (seg.end_ms or seg.start_ms + 4000) / 1000)
            moments.append({
                "start_s": round(start, 1), "end_s": round(end, 1),
                "story_role": roles[i], "emotion": mood,
                "narration": f"Scene {i+1}: {seg.text[:50]}...",
            })
        hooks = {"sad": "Is kahani ka ending rona pakka hai...",
                 "motivational": "Yeh story dekh ke aap bhi uthoge..."}
        return {"hook": hooks.get(mood, "Dekho yeh kahani..."),
                "clips": moments, "cta": "Follow for more"}
