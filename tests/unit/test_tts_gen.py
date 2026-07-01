"""G1 TTS provider tests: macOS `say` (real audio) + ElevenLabs (mocked + paid-gated)."""

from __future__ import annotations

import shutil

import pytest


def test_say_tts_produces_real_audio():
    if not shutil.which("say"):
        pytest.skip("macOS `say` not available")
    from reelforge.data.media import probe_duration_ms
    from reelforge.data.store import get_asset_store
    from reelforge.providers.gen.tts_say import SayTTS

    ref = SayTTS(tenant_id="self").synthesize("The hook in the first three seconds decides everything.")
    path = get_asset_store().get_local(ref.asset_id, "self")
    assert path.read_bytes()[:4] == b"RIFF"  # real WAV
    assert (probe_duration_ms(path) or 0) > 500


def test_elevenlabs_mocked(monkeypatch):
    from reelforge.providers.gen import tts_elevenlabs as el
    from reelforge.providers.gen.tts_elevenlabs import ElevenLabsTTS

    monkeypatch.setattr(el, "_elevenlabs_post", lambda *a, **k: b"\xff\xfbMP3DATA")
    monkeypatch.setenv("ELEVENLABS_API_KEY", "fake-key")
    ref = ElevenLabsTTS(tenant_id="self").synthesize("hello", voice_ref_uri="elevenlabs:abc")
    assert ref.mime == "audio/mpeg"


def test_elevenlabs_gated_to_dryrun_without_allow_paid(monkeypatch):
    """allow_paid=false => registry returns DryRun even if providers.tts=elevenlabs."""
    from reelforge.core.config import load_config
    from reelforge.providers.base import Capability
    from reelforge.providers.registry import ProviderRegistry, reset_registry

    monkeypatch.setenv("REELFORGE__PROVIDERS__TTS", "elevenlabs")
    monkeypatch.setenv("REELFORGE__PROVIDERS__DRYRUN_ALL", "false")  # test the gate, not force_dryrun
    monkeypatch.setenv("REELFORGE__GENERATE__ALLOW_PAID", "false")
    reset_registry()
    reg = ProviderRegistry(load_config())
    assert reg.get(Capability.TTS).meta.name == "dryrun"  # gated off -> DryRun


def test_elevenlabs_enabled_with_allow_paid(monkeypatch):
    from reelforge.core.config import load_config
    from reelforge.providers.base import Capability
    from reelforge.providers.registry import ProviderRegistry, reset_registry

    monkeypatch.setenv("REELFORGE__PROVIDERS__TTS", "elevenlabs")
    monkeypatch.setenv("REELFORGE__PROVIDERS__DRYRUN_ALL", "false")
    monkeypatch.setenv("REELFORGE__GENERATE__ALLOW_PAID", "true")
    monkeypatch.setenv("ELEVENLABS_API_KEY", "fake-key")
    reset_registry()
    reg = ProviderRegistry(load_config())
    assert reg.get(Capability.TTS).meta.name == "elevenlabs"
