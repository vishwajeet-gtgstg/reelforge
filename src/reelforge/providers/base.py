"""Provider capability Protocols and metadata.

A "provider" is a single concrete implementation of ONE capability (e.g.
``asr:faster-whisper``, ``llm:ollama-qwen3``). Every capability has:
  - a Python Protocol (the contract)
  - a free/local DryRun impl (Phase 0 default)
  - a swap path to a stronger/paid impl (added in later phases)

Capabilities and their licenses are declared via ``ProviderMeta``; the registry
REFUSES to load any provider whose license is not in the allowed set
(Apache-2.0 / CC-BY-4.0 / CC0 / MIT) unless the tenant explicitly opts in. This
keeps non-commercial weights (pyannote-3.1, XTTS-v2, F5-TSS, Flux-dev) out by
default — see docs/components/subsystems/legal.md.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Protocol

from reelforge.core.types import (
    AssetRef,
    Diarization,
    SceneSegment,
    SpeakerTracks,
    Transcript,
)


class Capability(str, Enum):
    ASR = "asr"
    DIARIZATION = "diarization"
    ACTIVE_SPEAKER = "active_speaker"
    VISION = "vision"
    AUDIO_EVENTS = "audio_events"
    LLM = "llm"
    EMBEDDING = "embedding"
    IMAGE_GEN = "image_gen"
    TTS = "tts"
    VIDEO_GEN = "video_gen"
    AVATAR = "avatar"  # talking-head: face image + audio -> lip-synced video


class License(str, Enum):
    APACHE_2_0 = "Apache-2.0"
    MIT = "MIT"
    CC_BY_4_0 = "CC-BY-4.0"
    CC0 = "CC0"
    # Non-commercial / restricted — blocked by the registry unless tenant opts in:
    CC_BY_NC = "CC-BY-NC"
    NON_COMMERCIAL = "NonCommercial"
    RESEARCH = "ResearchOnly"


ALLOWED_LICENSES_DEFAULT = {
    License.APACHE_2_0,
    License.MIT,
    License.CC_BY_4_0,
    License.CC0,
}

NON_COMMERCIAL_LICENSES = {License.CC_BY_NC, License.NON_COMMERCIAL, License.RESEARCH}


class Tier(str, Enum):
    DRYRUN = "dryrun"
    LOCAL = "local"
    CLOUD_FREE = "cloud_free"
    PAID = "paid"


@dataclass
class ProviderMeta:
    """Declared by each provider via the @provider decorator."""

    name: str
    capability: Capability
    license: License
    tier: Tier
    version: str = "0.0.1"
    cost_usd_per_call_max: float = 0.0
    timeout_seconds: float = 120.0
    max_concurrency: int = 1
    requires_opt_in: bool = field(default=False)
    extra: dict[str, Any] = field(default_factory=dict)


# --------------------------------------------------------------------------- #
# Capability Protocols (the contracts every provider impl must satisfy)
# --------------------------------------------------------------------------- #


class ASRProvider(Protocol):
    meta: ProviderMeta

    def transcribe(self, audio: AssetRef, *, lang_hint: str | None = None) -> Transcript: ...


class DiarizationProvider(Protocol):
    meta: ProviderMeta

    def diarize(self, audio: AssetRef) -> Diarization: ...


class ActiveSpeakerProvider(Protocol):
    meta: ProviderMeta

    def run(self, video: AssetRef, diarization: Diarization) -> SpeakerTracks: ...


class VisionProvider(Protocol):
    meta: ProviderMeta

    def segment(self, video: AssetRef) -> list[SceneSegment]: ...


class AudioEventsProvider(Protocol):
    meta: ProviderMeta

    def analyze(self, audio: AssetRef) -> dict[str, Any]:
        """Return energy/pitch/laughs/emphasis signals."""


class LLMProvider(Protocol):
    meta: ProviderMeta

    def complete(self, system: str, user: str, *, json_schema: dict | None = None) -> str: ...


class EmbeddingProvider(Protocol):
    meta: ProviderMeta

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class ImageGenProvider(Protocol):
    meta: ProviderMeta

    def generate(self, prompt: str, *, ref_face_uri: str | None = None) -> AssetRef: ...


class TTSProvider(Protocol):
    meta: ProviderMeta

    def synthesize(self, text: str, *, voice_ref_uri: str | None = None) -> AssetRef: ...


class VideoGenProvider(Protocol):
    meta: ProviderMeta

    def generate(self, prompt: str, *, duration_s: float = 3.0) -> AssetRef: ...


class AvatarProvider(Protocol):
    """Talking-head: a face image + an audio clip -> a lip-synced talking video."""

    meta: ProviderMeta

    def generate(self, face_image_uri: str, audio_uri: str, *,
                 duration_s: float | None = None, aspect: str = "9:16") -> AssetRef: ...


__all__ = [
    "Capability",
    "License",
    "Tier",
    "ProviderMeta",
    "ALLOWED_LICENSES_DEFAULT",
    "NON_COMMERCIAL_LICENSES",
    "ASRProvider",
    "DiarizationProvider",
    "ActiveSpeakerProvider",
    "VisionProvider",
    "AudioEventsProvider",
    "LLMProvider",
    "EmbeddingProvider",
    "ImageGenProvider",
    "TTSProvider",
    "VideoGenProvider",
    "AvatarProvider",
]
