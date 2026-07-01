"""ElevenLabs TTS provider (paid, best quality + Hindi/Hinglish) — credential-gated.

POST /v1/text-to-speech/{voice_id} with ``xi-api-key``; returns MPEG audio. ``model_id``
``eleven_multilingual_v2`` covers Hindi. Clones via ``voice_ref_uri`` (an ElevenLabs voice
id). Gated: requires ``generate.allow_paid=true`` (registry) AND ``ELEVENLABS_API_KEY``.
Cost tracking (per 1K chars) wires into the CostLedger with the G5 cost dashboard.
"""

from __future__ import annotations

import os
import tempfile

import httpx

from reelforge.core.errors import NonRetriableError
from reelforge.core.types import AssetRef
from reelforge.providers.base import Capability, License, ProviderMeta, Tier, TTSProvider
from reelforge.providers.registry import provider

_DEFAULT_VOICE = "21m00Tvm4TlyDqo7HQU5"  # ElevenLabs "Rachel" default; override via voice_ref_uri
_MODEL = "eleven_multilingual_v2"
_URL = "https://api.elevenlabs.io/v1/text-to-speech/{voice}/stream?output_format=mp3_44100_128"


def _elevenlabs_post(url: str, headers: dict, payload: dict) -> bytes:
    """Indirection so tests can monkeypatch the ElevenLabs call."""
    with httpx.Client(timeout=180) as client:
        r = client.post(url, headers=headers, json=payload)
    if r.status_code >= 400:
        raise NonRetriableError(f"ElevenLabs API error {r.status_code}: {r.text[:200]}")
    return r.content


@provider(ProviderMeta(
    name="elevenlabs", capability=Capability.TTS, license=License.MIT, tier=Tier.PAID,
    cost_usd_per_call_max=0.0, timeout_seconds=180, max_concurrency=2, requires_opt_in=True,
))
class ElevenLabsTTS:
    def __init__(self, tenant_id: str = "self") -> None:
        self.tenant_id = tenant_id
        self.api_key = os.environ.get("ELEVENLABS_API_KEY", "")

    def synthesize(self, text: str, *, voice_ref_uri: str | None = None) -> AssetRef:
        from reelforge.data.store import get_asset_store

        if not self.api_key:
            raise NonRetriableError("ELEVENLABS_API_KEY not set (generate.allow_paid=true)")
        voice = (voice_ref_uri or _DEFAULT_VOICE).replace("elevenlabs:", "")
        audio = _elevenlabs_post(
            _URL.format(voice=voice),
            headers={"xi-api-key": self.api_key, "content-type": "application/json", "accept": "audio/mpeg"},
            payload={"text": text[:4800], "model_id": _MODEL, "voice_settings": {"stability": 0.5, "similarity_boost": 0.75}},
        )
        tmp = tempfile.NamedTemporaryFile(suffix=".mp3", delete=False)
        tmp.write(audio)
        tmp.close()
        return get_asset_store().put(
            tmp.name, tenant_id=self.tenant_id, kind="audio", mime="audio/mpeg",
            original_name="voiceover.mp3", move=True,
        )
