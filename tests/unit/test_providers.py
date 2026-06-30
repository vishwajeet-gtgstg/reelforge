"""Unit tests for the DryRun providers (they satisfy the Protocols + are deterministic)."""

from reelforge.core.config import load_config
from reelforge.core.types import AssetRef
from reelforge.providers import (
    Capability,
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
    get_registry,
)
from reelforge.providers.dryrun import dryrun_retention_snapshot


def _audio_ref() -> AssetRef:
    return AssetRef(asset_id="a" * 64, tenant_id="self", kind="audio", mime="audio/wav",
                    uri="asset://" + "a" * 64)


def _video_ref() -> AssetRef:
    return AssetRef(asset_id="b" * 64, tenant_id="self", kind="video", mime="video/mp4",
                    uri="asset://" + "b" * 64)


def test_asr_returns_word_timestamps():
    t = DryRunASR().transcribe(_audio_ref())
    assert t.segments
    assert all(w.start_ms < w.end_ms for w in t.segments[0].words)
    assert "en" in t.detected_langs


def test_diarization_returns_speakers():
    d = DryRunDiarization().diarize(_audio_ref())
    assert d.speakers


def test_active_speaker_has_reframe_hint():
    dia = DryRunDiarization().diarize(_audio_ref())
    tracks = DryRunActiveSpeaker().run(_video_ref(), dia)
    assert tracks.tracks
    assert 0.0 <= tracks.tracks[0].reframe_hint.crop_x <= 1.0


def test_vision_segments_match_count():
    segs = DryRunVision().segment(_video_ref())
    assert len(segs) == 6


def test_audio_events_has_energy():
    ev = DryRunAudioEvents().analyze(_audio_ref())
    assert "energy" in ev and len(ev["energy"]) == 6


def test_llm_embeds_deterministic():
    e = DryRunLLM().embed(["hello", "hello"])
    assert e[0] == e[1] and len(e[0]) == 8


def test_media_producers_materialise_assets():
    for inst in (DryRunImageGen(), DryRunTTS(), DryRunVideoGen()):
        ref = (inst.generate("x") if inst.meta.capability != Capability.TTS else inst.synthesize("x"))
        assert ref.asset_id and ref.asset_id != ""


def test_registry_dryrun_all_forces_dryrun():
    # dryrun profile sets providers.dryrun_all=true -> every capability is DryRun,
    # decoupled from safety.dry_run (which only governs publishing).
    reg = get_registry(load_config())  # dryrun profile
    for cap in Capability:
        assert reg.get(cap).meta.name == "dryrun"


def test_retention_snapshot_has_spikes():
    snap = dryrun_retention_snapshot(video_id="v1", channel_id="c1")
    assert snap.spikes and snap.curve[0].watch_ratio == 1.0
