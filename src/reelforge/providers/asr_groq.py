"""Groq hosted ASR (whisper-large-v3) — best-in-class Hindi, fast, free tier.

Groq's audio transcription API (OpenAI-compatible): POST /audio/transcriptions with
model=whisper-large-v3 + verbose_json (segment + word timestamps). Handles music-heavy /
accented audio far better than local small/medium faster-whisper (which garbles Hindi).

Implements the ASRProvider Protocol. Registered via @provider; flip
`providers.asr = "groq_whisper"` in config/local.toml to use it.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile

import httpx

from reelforge.core.logging import get_logger
from reelforge.core.types import Diarization, Transcript, TranscriptSegment, Word
from reelforge.providers.base import Capability, License, ProviderMeta, Tier
from reelforge.providers.registry import provider

log = get_logger("reelforge.providers.asr_groq")

_GROQ_URL = "https://api.groq.com/openai/v1/audio/transcriptions"


@provider(ProviderMeta(
    name="groq_whisper", capability=Capability.ASR, license=License.MIT, tier=Tier.CLOUD_FREE,
    cost_usd_per_call_max=0.0, timeout_seconds=300, max_concurrency=2,
))
class GroqWhisperASR:
    """Groq whisper-large-v3 → word/segment-level Transcript (excellent on Hindi)."""

    def __init__(self, tenant_id: str = "self", model: str | None = None,
                 api_key_env: str | None = None, language: str | None = None) -> None:
        from reelforge.core.config import load_config

        s = load_config()
        cfg = getattr(s.providers, "asr_groq", None) or {}
        self.model = model or cfg.get("model", "whisper-large-v3")
        self.api_key = os.environ.get(cfg.get("api_key_env", "GROQ_KEY"), "")
        self.language = language if language is not None else cfg.get("language")
        self.tenant_id = tenant_id

    def _to_mp3(self, path: str) -> str:
        # Groq accepts mp3/wav/etc; re-encode video audio to a small mono mp3 for upload.
        if str(path).lower().endswith((".mp3", ".wav", ".m4a", ".flac", ".ogg")):
            return str(path)
        if not shutil.which("ffmpeg"):
            return str(path)
        tmp = tempfile.NamedTemporaryFile(suffix=".mp3", delete=False)
        tmp.close()
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", str(path),
             "-ac", "1", "-ar", "16000", "-b:a", "64k", tmp.name],
            check=True, timeout=180,
        )
        return tmp.name

    # -- ASRProvider -------------------------------------------------------- #
    def transcribe(self, audio, *, lang_hint: str | None = None) -> Transcript:
        from reelforge.data.store import get_asset_store

        if not self.api_key:
            raise RuntimeError("GROQ_KEY not set (required for groq_whisper ASR)")
        path = get_asset_store().get_local(audio.asset_id, self.tenant_id)
        # Groq rejects extensionless filenames, and content-addressed asset paths have
        # no suffix — so gate on the actual file extension, not the asset kind.
        mp3 = str(path) if str(path).lower().endswith(
            (".mp3", ".wav", ".m4a", ".flac", ".ogg", ".mp4", ".webm")
        ) else self._to_mp3(path)
        lang = self.language or lang_hint or None

        log.info("asr_groq.transcribe", asset=audio.asset_id[:12], language=lang or "auto",
                 model=self.model)
        with open(mp3, "rb") as f:
            r = httpx.post(
                _GROQ_URL,
                headers={"Authorization": f"Bearer {self.api_key}"},
                data={"model": self.model, "response_format": "verbose_json",
                      **({"language": lang} if lang else {})},
                files={"file": (os.path.basename(mp3), f, "audio/mpeg")},
                timeout=300,
            )
        if r.status_code >= 400:
            raise RuntimeError(f"Groq ASR error {r.status_code}: {r.text[:300]}")
        data = r.json()

        out: list[TranscriptSegment] = []
        segs = data.get("segments") or []
        if not segs and data.get("text"):  # no segment timings -> wrap whole text as one
            segs = [{"start": 0.0, "end": data.get("duration") or 0.0,
                     "text": data["text"], "words": []}]
        for i, seg in enumerate(segs):
            words = []
            for w in seg.get("words", []):
                t = (w.get("word") or "").strip()
                if t:
                    words.append(Word(start_ms=int((w.get("start") or 0) * 1000),
                                      end_ms=int((w.get("end") or 0) * 1000), text=t))
            if not words:
                words = [Word(start_ms=int((seg.get("start") or 0) * 1000),
                              end_ms=int((seg.get("end") or 0) * 1000),
                              text=(seg.get("text") or "").strip())]
            out.append(TranscriptSegment(
                seg_id=f"seg_{i}",
                start_ms=int((seg.get("start") or 0) * 1000),
                end_ms=int((seg.get("end") or 0) * 1000),
                text=(seg.get("text") or "").strip(), speaker="SPEAKER_00", words=words,
            ))

        langs = [data["language"]] if data.get("language") else []
        log.info("asr_groq.done", segments=len(out), language=langs)
        return Transcript(
            asset_id=audio.asset_id, segments=out, detected_langs=langs,
            diarization=Diarization(speakers=["SPEAKER_00"]),
        )
