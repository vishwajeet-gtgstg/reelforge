"""Real ASR provider: faster-whisper (CTranslate2 backend, CPU int8 — no torch/GPU).

This is the Phase 1.1 path to real transcription. Whisper models are MIT-licensed;
faster-whisper is MIT. Safe on the M3/16GB at the "small" model + int8; bump to
large-v3 on a GPU box via config/local.toml.

Implements the ASRProvider Protocol. Registered via @provider so flipping
`providers.asr = "faster-whisper"` is the only change needed to go real.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile

from reelforge.core.logging import get_logger
from reelforge.core.types import Diarization, Transcript, TranscriptSegment, Word
from reelforge.providers.base import ASRProvider, Capability, License, ProviderMeta, Tier
from reelforge.providers.registry import provider

log = get_logger("reelforge.providers.asr")


@provider(ProviderMeta(
    name="faster-whisper", capability=Capability.ASR, license=License.MIT, tier=Tier.LOCAL,
    cost_usd_per_call_max=0.0, timeout_seconds=900, max_concurrency=1,
))
class FasterWhisperASR:
    """faster-whisper ASR -> word-level Transcript (language-detected, VAD-filtered)."""

    def __init__(self, tenant_id: str = "self", model: str | None = None,
                 device: str | None = None, compute_type: str | None = None,
                 language: str | None = None) -> None:
        from reelforge.core.config import load_config

        s = load_config()
        cfg = getattr(s.providers, "asr_faster_whisper", None) or {}
        self.model_name = model or cfg.get("model", "small")
        self.device = device or cfg.get("device", "cpu")
        self.compute_type = compute_type or cfg.get("compute_type", "int8")
        # language=None means auto-detect (per-segment); TOML omits the key for auto.
        self.language = language if language is not None else cfg.get("language")
        self.tenant_id = tenant_id
        self._model = None  # lazy: don't download until first transcribe

    def _load(self):
        if self._model is None:
            from faster_whisper import WhisperModel

            log.info("asr.load", model=self.model_name, device=self.device,
                     compute_type=self.compute_type)
            self._model = WhisperModel(self.model_name, device=self.device,
                                       compute_type=self.compute_type)
        return self._model

    def _to_wav(self, path: str) -> str:
        # faster-whisper (via pyav) can read many containers, but extracting a clean
        # 16kHz mono WAV is the most robust path and avoids video-decode edge cases.
        if str(path).lower().endswith((".wav", ".mp3", ".m4a", ".flac", ".ogg")):
            return str(path)
        if not shutil.which("ffmpeg"):
            return str(path)  # let faster-whisper try directly
        tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
        tmp.close()
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", str(path),
             "-ac", "1", "-ar", "16000", tmp.name],
            check=True, timeout=180,
        )
        return tmp.name

    # -- ASRProvider -------------------------------------------------------- #
    def transcribe(self, audio, *, lang_hint: str | None = None) -> Transcript:
        from reelforge.data.store import get_asset_store

        path = get_asset_store().get_local(audio.asset_id, self.tenant_id)
        # If ingestion already extracted audio (kind == "audio"), use it directly;
        # otherwise (video) extract a 16kHz mono WAV.
        wav = str(path) if getattr(audio, "kind", None) == "audio" else self._to_wav(path)
        model = self._load()
        lang = self.language or lang_hint or None

        log.info("asr.transcribe", asset_id=audio.asset_id[:12], language=lang or "auto")
        segments, info = model.transcribe(
            wav, language=lang, word_timestamps=True, vad_filter=True,
        )

        out: list[TranscriptSegment] = []
        for i, seg in enumerate(segments):
            words = [
                Word(start_ms=int((w.start or 0) * 1000), end_ms=int((w.end or 0) * 1000),
                     text=w.word.strip(), score=getattr(w, "probability", None))
                for w in (seg.words or []) if w.word.strip()
            ]
            if not words:  # no word timings -> one word spanning the segment
                words = [Word(start_ms=int((seg.start or 0) * 1000),
                              end_ms=int((seg.end or 0) * 1000), text=seg.text.strip())]
            out.append(TranscriptSegment(
                seg_id=f"seg_{i}",
                start_ms=int((seg.start or 0) * 1000), end_ms=int((seg.end or 0) * 1000),
                text=seg.text.strip(), speaker="SPEAKER_00", words=words,
            ))

        langs = [info.language] if getattr(info, "language", None) else []
        log.info("asr.done", segments=len(out), language=langs,
                 duration_s=getattr(info, "duration", 0))
        return Transcript(
            asset_id=audio.asset_id, segments=out, detected_langs=langs,
            diarization=Diarization(speakers=["SPEAKER_00"]),  # real diarization = Phase 1.2
        )
