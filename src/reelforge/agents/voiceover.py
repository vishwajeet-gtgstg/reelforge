"""Voiceover agent: Script -> TTS audio AssetRef + timed captions.

Calls TTSProvider.synthesize(full_text, voice_ref_uri). Captions are built from the script
split into phrases with even timing across the target duration (real word alignment from
ElevenLabs lands in G1). Returns (audio_ref, captions).
"""

from __future__ import annotations

from reelforge.agents.base import Agent, StepContext
from reelforge.core.types import Caption, Script


class VoiceoverAgent(Agent):
    """Synthesize the script's voiceover and derive timed captions."""

    name = "voiceover"
    skills = [{"id": "synthesize-voice", "name": "Synthesize Voiceover",
               "description": "TTS the script + derive captions."}]

    def run(self, ctx: StepContext, script: Script, *, voice_ref_uri: str | None = None):
        from reelforge.providers.base import Capability

        tts = ctx.registry.get(Capability.TTS)
        audio = tts.synthesize(script.full_text, voice_ref_uri=voice_ref_uri)
        captions = _captions_from_script(script)
        return audio, captions


def _captions_from_script(script: Script, target_ms: int | None = None) -> list[Caption]:
    """Split the script into caption phrases with even timing across the duration."""
    dur = target_ms or script.target_duration_ms or 45_000
    phrases: list[tuple[str, list[str]]] = []
    if script.hook:
        phrases.append(("hook", script.hook.split()))
    for beat in script.body_sections:
        phrases.append(("body", beat.split()))
    if script.cta:
        phrases.append(("cta", script.cta.split()))
    if not phrases:
        return []
    per = dur / len(phrases)
    captions: list[Caption] = []
    for i, (_kind, words) in enumerate(phrases):
        start = int(i * per)
        end = int((i + 1) * per)
        wstep = (end - start) / max(len(words), 1)
        captions.append(Caption(
            start_ms=start, end_ms=end, words=words, style="word_karaoke", face_safe=True,
            word_times=[[int(start + j * wstep), int(start + (j + 1) * wstep)] for j in range(len(words))],
        ))
    return captions
