"""Transcription agent: ASR + diarization -> word-level Transcript (Hinglish-aware)."""

from __future__ import annotations

from reelforge.agents.base import Agent, StepContext
from reelforge.providers.base import Capability


class TranscriptionAgent(Agent):
    """Transcribe audio: ASR + diarization + word timestamps + language detect."""

    name = "transcription"
    skills = [{"id": "transcribe-audio", "name": "Transcribe Audio", "description": "ASR + diarization with word timestamps."}]

    def run(self, ctx: StepContext, audio_ref, lang_hint: str | None = None):
        asr = ctx.registry.get(Capability.ASR)
        dia = ctx.registry.get(Capability.DIARIZATION)
        transcript = asr.transcribe(audio_ref, lang_hint=lang_hint)
        diarization = dia.diarize(audio_ref)
        transcript.diarization = diarization
        return transcript
