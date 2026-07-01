"""DryRun providers — deterministic fixtures for every capability.

Selecting the ``dryrun`` profile makes the ENTIRE pipeline run with no network,
no models, and no posts. These impls are real (they satisfy the Protocols and are
unit-tested) so the provider abstraction is exercised end-to-end; swapping any one
for a local/cloud impl later changes nothing upstream.

Media-producing providers (image_gen/tts/video_gen) materialise tiny placeholder
bytes into the asset store so downstream AssetRefs resolve. Real bytes arrive in
later phases.
"""

from __future__ import annotations

import json
from typing import Any

from reelforge.core.types import (
    AssetRef,
    Diarization,
    RetentionPoint,
    RetentionSnapshot,
    SceneSegment,
    SpeakerTrack,
    SpeakerTracks,
    Transcript,
    TranscriptSegment,
    Word,
)
from reelforge.providers.base import (
    ASRProvider,
    ActiveSpeakerProvider,
    AudioEventsProvider,
    AvatarProvider,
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

# --- media materialisation (placeholder bytes for dry-run) ----------------- #


def _placeholder_asset(
    *, tenant_id: str, kind: str, mime: str, name: str, payload: bytes
) -> AssetRef:
    from reelforge.data.store import get_asset_store

    return get_asset_store().put_bytes(
        payload, tenant_id=tenant_id, kind=kind, mime=mime, original_name=name
    )


# --------------------------------------------------------------------------- #
# ASR
# --------------------------------------------------------------------------- #


# A small, fixed corpus so clip discovery/scoring have something realistic to chew on.
_FIXTURE_LINES = [
    "Here is the one thing nobody tells you about going viral with short videos.",
    "The hook in the first three seconds decides everything — most people get it wrong.",
    "Watch what happens to retention when you add captions and pattern interrupts.",
    "Number three: cut the fluff, keep only the spike moments where viewers stay.",
    "If you do this consistently, the algorithm starts pushing your reels to new audiences.",
    "That is the exact playbook big creators use to monetize fast — try it this week.",
]


class DryRunASR:
    meta = ProviderMeta(
        name="dryrun", capability=Capability.ASR, license=License.APACHE_2_0, tier=Tier.DRYRUN
    )

    def transcribe(self, audio: AssetRef, *, lang_hint: str | None = None) -> Transcript:
        # Deterministic transcript spanning ~60s, 6 segments of ~10s each.
        seg_ms = 10_000
        segments: list[TranscriptSegment] = []
        for i, line in enumerate(_FIXTURE_LINES):
            start = i * seg_ms
            words = line.split()
            wstep = seg_ms // max(len(words), 1)
            segments.append(
                TranscriptSegment(
                    seg_id=f"seg_{i}",
                    start_ms=start,
                    end_ms=start + seg_ms,
                    text=line,
                    speaker="SPEAKER_00",
                    words=[
                        Word(start_ms=start + j * wstep, end_ms=start + (j + 1) * wstep, text=w)
                        for j, w in enumerate(words)
                    ],
                )
            )
        return Transcript(
            asset_id=audio.asset_id,
            segments=segments,
            detected_langs=[lang_hint or "en"],
            diarization=Diarization(speakers=["SPEAKER_00"]),
        )


# --------------------------------------------------------------------------- #
# Diarization
# --------------------------------------------------------------------------- #


class DryRunDiarization:
    meta = ProviderMeta(
        name="dryrun",
        capability=Capability.DIARIZATION,
        license=License.CC_BY_4_0,
        tier=Tier.DRYRUN,
    )

    def diarize(self, audio: AssetRef) -> Diarization:
        return Diarization(speakers=["SPEAKER_00"])


# --------------------------------------------------------------------------- #
# Active speaker
# --------------------------------------------------------------------------- #


class DryRunActiveSpeaker:
    meta = ProviderMeta(
        name="dryrun",
        capability=Capability.ACTIVE_SPEAKER,
        license=License.APACHE_2_0,
        tier=Tier.DRYRUN,
    )

    def run(self, video: AssetRef, diarization: Diarization) -> SpeakerTracks:
        from reelforge.core.types import ReframeHint

        speaker = diarization.speakers[0] if diarization.speakers else "SPEAKER_00"
        return SpeakerTracks(
            tracks=[
                SpeakerTrack(
                    track_id="trk_0",
                    speaker=speaker,
                    is_active=[(0, 60_000)],
                    reframe_hint=ReframeHint(crop_x=0.5, crop_y=0.45, scale=1.0, confidence=0.95),
                )
            ]
        )


# --------------------------------------------------------------------------- #
# Vision / segmentation
# --------------------------------------------------------------------------- #


class DryRunVision:
    meta = ProviderMeta(
        name="dryrun", capability=Capability.VISION, license=License.APACHE_2_0, tier=Tier.DRYRUN
    )

    def segment(self, video: AssetRef) -> list[SceneSegment]:
        labels = ["intro", "hook", "explanation", "example", "cta", "outro"]
        return [
            SceneSegment(
                seg_id=f"scene_{i}",
                start_ms=i * 10_000,
                end_ms=(i + 1) * 10_000,
                shot_type="talking_head",
                scene_label=labels[i % len(labels)],
                keywords=["viral", "retention", "reels"][i % 3 :],
            )
            for i in range(6)
        ]


# --------------------------------------------------------------------------- #
# Audio events
# --------------------------------------------------------------------------- #


class DryRunAudioEvents:
    meta = ProviderMeta(
        name="dryrun",
        capability=Capability.AUDIO_EVENTS,
        license=License.MIT,
        tier=Tier.DRYRUN,
    )

    def analyze(self, audio: AssetRef) -> dict[str, Any]:
        # Synthetic energy curve with a spike near the hook (segment 1) and CTA (segment 5).
        return {
            "energy": [0.3, 0.9, 0.4, 0.5, 0.4, 0.8],
            "laughs": [(15_000, 17_000)],
            "emphasis": [10_000, 50_000],
        }


# --------------------------------------------------------------------------- #
# LLM / Embedding
# --------------------------------------------------------------------------- #


class DryRunLLM:
    meta = ProviderMeta(
        name="dryrun", capability=Capability.LLM, license=License.APACHE_2_0, tier=Tier.DRYRUN
    )

    def complete(self, system: str, user: str, *, json_schema: dict | None = None) -> str:
        # Return a tiny valid JSON envelope callers can fall back on; agents using
        # the LLM for free text get a short canned string.
        if json_schema:
            return json.dumps({"ok": True, "text": "dryrun-llm-response"})
        return "dryrun-llm-response"

    def embed(self, texts: list[str]) -> list[list[float]]:
        # Deterministic 8-dim pseudo-embedding from char sums (good enough for dry-run similarity).
        out = []
        for t in texts:
            h = sum(ord(c) for c in t) % 997
            out.append([((h >> i) & 1) * 1.0 for i in range(8)])
        return out


class DryRunEmbedding:
    meta = ProviderMeta(
        name="dryrun",
        capability=Capability.EMBEDDING,
        license=License.APACHE_2_0,
        tier=Tier.DRYRUN,
    )

    def embed(self, texts: list[str]) -> list[list[float]]:
        return DryRunLLM().embed(texts)


# --------------------------------------------------------------------------- #
# Image / TTS / Video generation (materialise placeholder media)
# --------------------------------------------------------------------------- #


class DryRunImageGen:
    meta = ProviderMeta(
        name="dryrun", capability=Capability.IMAGE_GEN, license=License.APACHE_2_0, tier=Tier.DRYRUN
    )

    def __init__(self, tenant_id: str = "self") -> None:
        self.tenant_id = tenant_id

    def generate(self, prompt: str, *, ref_face_uri: str | None = None) -> AssetRef:
        return _placeholder_asset(
            tenant_id=self.tenant_id,
            kind="image",
            mime="image/png",
            name="dryrun_broll.png",
            payload=b"\x89PNG\r\n\x1a\n" + b"dryrun-broll:" + prompt.encode()[:64],
        )


class DryRunTTS:
    meta = ProviderMeta(
        name="dryrun", capability=Capability.TTS, license=License.APACHE_2_0, tier=Tier.DRYRUN
    )

    def __init__(self, tenant_id: str = "self") -> None:
        self.tenant_id = tenant_id

    def synthesize(self, text: str, *, voice_ref_uri: str | None = None) -> AssetRef:
        return _placeholder_asset(
            tenant_id=self.tenant_id,
            kind="audio",
            mime="audio/wav",
            name="dryrun_voiceover.wav",
            payload=b"RIFF" + b"dryrun-tts:" + text.encode()[:64],
        )


class DryRunVideoGen:
    meta = ProviderMeta(
        name="dryrun", capability=Capability.VIDEO_GEN, license=License.APACHE_2_0, tier=Tier.DRYRUN
    )

    def __init__(self, tenant_id: str = "self") -> None:
        self.tenant_id = tenant_id

    def generate(self, prompt: str, *, duration_s: float = 3.0) -> AssetRef:
        return _placeholder_asset(
            tenant_id=self.tenant_id,
            kind="video",
            mime="video/mp4",
            name="dryrun_clip.mp4",
            payload=b"\x00\x00\x00\x18ftyp" + b"dryrun-video:" + prompt.encode()[:64],
        )


class DryRunAvatar:
    meta = ProviderMeta(
        name="dryrun", capability=Capability.AVATAR, license=License.APACHE_2_0, tier=Tier.DRYRUN
    )

    def __init__(self, tenant_id: str = "self") -> None:
        self.tenant_id = tenant_id

    def generate(self, face_image_uri: str, audio_uri: str, *,
                 duration_s: float | None = None, aspect: str = "9:16") -> AssetRef:
        return _placeholder_asset(
            tenant_id=self.tenant_id,
            kind="video",
            mime="video/mp4",
            name="dryrun_avatar.mp4",
            payload=b"\x00\x00\x00\x18ftyp" + b"dryrun-avatar:" + (face_image_uri or "").encode()[:48],
        )


# --------------------------------------------------------------------------- #
# Retention (used by retention_analytics; not a "provider" but kept here as a
# dry-run fetcher so the feedback loop runs without YouTube Analytics access)
# --------------------------------------------------------------------------- #


def dryrun_retention_snapshot(*, video_id: str, channel_id: str) -> RetentionSnapshot:
    """A synthetic retention curve with a hook spike and a mid-drop."""
    curve = [
        RetentionPoint(elapsed_ratio=0.0, watch_ratio=1.0),
        RetentionPoint(elapsed_ratio=0.05, watch_ratio=0.92),  # strong hook hold
        RetentionPoint(elapsed_ratio=0.25, watch_ratio=0.74),
        RetentionPoint(elapsed_ratio=0.5, watch_ratio=0.55),  # mid drop
        RetentionPoint(elapsed_ratio=0.75, watch_ratio=0.48),
        RetentionPoint(elapsed_ratio=0.95, watch_ratio=0.45),  # CTA hold
        RetentionPoint(elapsed_ratio=1.0, watch_ratio=0.43),
    ]
    return RetentionSnapshot(
        video_id=video_id,
        channel_id=channel_id,
        curve=curve,
        relative_retention=1.05,
        spikes=[(0.05, 0.92), (0.95, 0.45)],
    )


ALL_DRYRUN = {
    Capability.ASR: DryRunASR,
    Capability.DIARIZATION: DryRunDiarization,
    Capability.ACTIVE_SPEAKER: DryRunActiveSpeaker,
    Capability.VISION: DryRunVision,
    Capability.AUDIO_EVENTS: DryRunAudioEvents,
    Capability.LLM: DryRunLLM,
    Capability.EMBEDDING: DryRunEmbedding,
    Capability.IMAGE_GEN: DryRunImageGen,
    Capability.TTS: DryRunTTS,
    Capability.VIDEO_GEN: DryRunVideoGen,
    Capability.AVATAR: DryRunAvatar,
}
