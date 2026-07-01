"""Free local TTS via macOS ``say`` (no API key, no GPU, zero cost).

Gives the generate pipeline a REAL voiceover with no credentials — ideal for iterating on
the format/flow. Quality is the system voice (good for English; limited Hindi). Swap to
ElevenLabs (``tts_elevenlabs``) for broadcast quality + Hindi when you have a key.

Only registered on macOS (where ``say`` exists); elsewhere the registry falls this
capability back to DryRun.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile

if not shutil.which("say"):
    raise ImportError("macOS `say` not available; tts_say not registered")

from reelforge.core.errors import NonRetriableError
from reelforge.core.types import AssetRef
from reelforge.providers.base import Capability, License, ProviderMeta, Tier, TTSProvider
from reelforge.providers.registry import provider


@provider(ProviderMeta(
    name="macos_say", capability=Capability.TTS, license=License.MIT, tier=Tier.LOCAL,
    cost_usd_per_call_max=0.0, timeout_seconds=180, max_concurrency=1,
))
class SayTTS:
    """macOS `say` -> 16k mono WAV AssetRef (free, local)."""

    def __init__(self, tenant_id: str = "self") -> None:
        self.tenant_id = tenant_id

    def synthesize(self, text: str, *, voice_ref_uri: str | None = None) -> AssetRef:
        from reelforge.data.store import get_asset_store

        aiff = tempfile.NamedTemporaryFile(suffix=".aiff", delete=False)
        aiff.close()
        wav = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
        wav.close()
        try:
            # `say` reads the text argument; -o writes AIFF. Voice is the system default
            # (voice_ref_uri ignored here — clones need ElevenLabs).
            subprocess.run(["say", "-o", aiff.name, text[:3000], "-r", "180"],
                           check=True, timeout=180)
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error", "-i", aiff.name,
                 "-ac", "1", "-ar", "22050", wav.name],
                check=True, timeout=180,
            )
        except Exception as e:  # noqa: BLE001
            raise NonRetriableError(f"macOS say TTS failed: {e}") from e
        return get_asset_store().put(
            wav.name, tenant_id=self.tenant_id, kind="audio", mime="audio/wav",
            original_name="voiceover.wav", move=True,
        )
