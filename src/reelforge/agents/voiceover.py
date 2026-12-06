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

        try:
            tts = ctx.registry.get(Capability.TTS)
            audio = tts.synthesize(script.full_text, voice_ref_uri=voice_ref_uri)
        except Exception as e:  # noqa: BLE001
            # One broken TTS provider must never kill a job — walk a fallback chain.
            import structlog

            structlog.get_logger("reelforge.agents.voiceover").warning(
                "voiceover.primary_failed", error=str(e)[:160])
            audio = self._fallback_synthesize(script, voice_ref_uri)
        captions = _captions_from_script(script)
        return audio, captions

    def _fallback_synthesize(self, script: Script, voice_ref_uri: str | None):
        import os

        chain = []
        if os.environ.get("ELEVENLABS_API_KEY"):
            from reelforge.providers.gen.tts_elevenlabs import ElevenLabsTTS

            chain.append(ElevenLabsTTS(tenant_id="self"))
        from reelforge.providers.gen.tts_edge import EdgeTTS
        from reelforge.providers.gen.tts_say import SayTTS

        chain.extend([EdgeTTS(tenant_id="self"), SayTTS(tenant_id="self")])
        last: Exception | None = None
        for tts in chain:
            try:
                return tts.synthesize(script.full_text, voice_ref_uri=voice_ref_uri)
            except Exception as e:  # noqa: BLE001
                last = e
        raise RuntimeError(f"all TTS providers failed; last error: {last}") from last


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
