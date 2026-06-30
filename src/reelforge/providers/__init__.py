"""Provider layer: capability Protocols + a plug-and-play registry.

Phase 0 ships DryRun providers for every capability. Real/local/cloud impls are
added in later phases by implementing the Protocol + ``@provider`` decorator and
flipping ``providers.<cap>`` in config — no upstream code changes.
"""

from reelforge.providers.base import (
    ALLOWED_LICENSES_DEFAULT,
    NON_COMMERCIAL_LICENSES,
    ASRProvider,
    ActiveSpeakerProvider,
    AudioEventsProvider,
    Capability,
    DiarizationProvider,
    EmbeddingProvider,
    ImageGenProvider,
    License,
    LLMProvider,
    ProviderMeta,
    Tier,
    TTSProvider,
    VideoGenProvider,
    VisionProvider,
)
from reelforge.providers.dryrun import (
    DryRunASR,
    DryRunActiveSpeaker,
    DryRunAudioEvents,
    DryRunDiarization,
    DryRunEmbedding,
    DryRunImageGen,
    DryRunLLM,
    DryRunTTS,
    DryRunVideoGen,
    DryRunVision,
    dryrun_retention_snapshot,
)
from reelforge.providers.registry import (
    ProviderRegistry,
    get_registry,
    provider,
)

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
    "DryRunASR",
    "DryRunDiarization",
    "DryRunActiveSpeaker",
    "DryRunVision",
    "DryRunAudioEvents",
    "DryRunLLM",
    "DryRunEmbedding",
    "DryRunImageGen",
    "DryRunTTS",
    "DryRunVideoGen",
    "dryrun_retention_snapshot",
    "ProviderRegistry",
    "get_registry",
    "provider",
]
