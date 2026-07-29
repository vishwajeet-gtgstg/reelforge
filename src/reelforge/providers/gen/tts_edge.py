"""Free multilingual TTS via Microsoft Edge read-aloud (``edge-tts``).

No API key, no GPU, $0/character. High-quality neural voices including Hindi
(``hi-IN-MadhurNeural``, ``hi-IN-SwaraNeural``) — a direct, free replacement for
ElevenLabs (and far better than macOS ``say``) for the generate pipeline's narration.

Voice is selectable via ``voice_ref_uri`` (an edge voice name) or the
``EDGE_TTS_VOICE`` env var; defaults to Hindi ``hi-IN-MadhurNeural``.

NB: ``edge-tts`` is async-only; we drive it from a fresh event loop per call
(the ReelForge orchestrator runs providers synchronously).
"""

from __future__ import annotations

import asyncio
import os
import tempfile

from reelforge.core.errors import NonRetriableError
from reelforge.core.types import AssetRef
from reelforge.providers.base import Capability, License, ProviderMeta, Tier
from reelforge.providers.registry import provider

DEFAULT_VOICE = os.environ.get("EDGE_TTS_VOICE", "hi-IN-MadhurNeural")


@provider(ProviderMeta(
    name="edge_tts", capability=Capability.TTS, license=License.MIT, tier=Tier.LOCAL,
    cost_usd_per_call_max=0.0, timeout_seconds=180, max_concurrency=2,
))
class EdgeTTS:
    """edge-tts -> mp3 AssetRef (free, multilingual, Hindi-capable)."""

    def __init__(self, tenant_id: str = "self") -> None:
        self.tenant_id = tenant_id

    def synthesize(self, text: str, *, voice_ref_uri: str | None = None) -> AssetRef:
        import edge_tts

        from reelforge.data.store import get_asset_store

        voice = voice_ref_uri or DEFAULT_VOICE
        mp3 = tempfile.NamedTemporaryFile(suffix=".mp3", delete=False)
        mp3.close()

        async def _run() -> None:
            # rate/volume tuning optional; default is natural.
            await edge_tts.Communicate(text[:3000], voice).save(mp3.name)

        try:
            # Fresh loop per call — robust whether or not a loop is already running.
            try:
                asyncio.run(_run())
            except RuntimeError:
                loop = asyncio.new_event_loop()
                try:
                    loop.run_until_complete(_run())
                finally:
                    loop.close()
        except Exception as e:  # noqa: BLE001
            raise NonRetriableError(f"edge-tts failed: {e}") from e

        return get_asset_store().put(
            mp3.name, tenant_id=self.tenant_id, kind="audio", mime="audio/mpeg",
            original_name="voiceover.mp3", move=True,
        )
