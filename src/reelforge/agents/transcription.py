"""Transcription agent: ASR + diarization -> word-level Transcript (Hinglish-aware).

With a real diarization provider (pyannote), speaker turns are mapped onto transcript
segments by midpoint overlap so multi-speaker podcasts get correct speaker labels.
"""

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
        _assign_speakers(transcript, diarization)
        return transcript


def _assign_speakers(transcript, diarization) -> None:
    """Label each transcript segment with the speaker whose turn covers its midpoint."""
    turns = getattr(diarization, "turns", None) or []
    if not turns:
        return  # no turn info -> leave ASR's default speaker labels
    for seg in transcript.segments:
        mid = (seg.start_ms + seg.end_ms) / 2
        speaker = seg.speaker or "SPEAKER_00"
        for s, e, label in turns:
            if s <= mid <= e:
                speaker = label
                break
        seg.speaker = speaker
