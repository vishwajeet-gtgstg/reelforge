"""Real audio-events provider: per-window RMS energy + emphasis spikes (dep-free).

clip_discovery uses the `energy` signal as its pacing/emphasis factor. DryRun returns a
synthetic curve; this computes the REAL curve by decoding the audio to 16kHz mono PCM via
ffmpeg and taking RMS over 1s windows (numpy). Emphasis spikes = windows above mean+1std.
No new dependency (numpy + ffmpeg only); openSMILE remains a swap path for richer features.
"""

from __future__ import annotations

import subprocess

import numpy as np

from reelforge.core.logging import get_logger
from reelforge.providers.base import AudioEventsProvider, Capability, License, ProviderMeta, Tier
from reelforge.providers.registry import provider

log = get_logger("reelforge.providers.audio_events")

_SR = 16000
_WINDOW = _SR  # 1s windows


@provider(ProviderMeta(
    name="rms", capability=Capability.AUDIO_EVENTS, license=License.MIT, tier=Tier.LOCAL,
    cost_usd_per_call_max=0.0, timeout_seconds=120, max_concurrency=1,
))
class RMSAudioEvents:
    """ffmpeg decode -> numpy RMS energy curve (0..1) + emphasis spike timestamps."""

    def __init__(self, tenant_id: str = "self") -> None:
        self.tenant_id = tenant_id

    def analyze(self, audio) -> dict:
        from reelforge.data.store import get_asset_store

        try:
            path = get_asset_store().get_local(audio.asset_id, self.tenant_id)
            proc = subprocess.run(
                ["ffmpeg", "-loglevel", "error", "-i", str(path),
                 "-f", "s16le", "-ac", "1", "-ar", str(_SR), "pipe:1"],
                capture_output=True, timeout=180,
            )
            raw = proc.stdout
            samples = (np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0)
        except Exception as e:  # noqa: BLE001
            log.warning("audio_events.fallback", error=str(e))
            return {"energy": [0.5], "emphasis": [], "laughs": []}

        nwin = len(samples) // _WINDOW
        if nwin == 0:
            rms = [float(np.sqrt(np.mean(samples ** 2)))] if samples.size else [0.0]
        else:
            rms = [float(np.sqrt(np.mean(samples[i * _WINDOW : (i + 1) * _WINDOW] ** 2)))
                   for i in range(nwin)]

        peak = max(rms) if rms else 0.0
        energy = [(r / peak) if peak > 1e-6 else 0.0 for r in rms]
        mean = float(np.mean(rms)) if rms else 0.0
        std = float(np.std(rms)) if rms else 0.0
        threshold = mean + std
        emphasis = [i * 1000 for i, r in enumerate(rms) if r >= threshold]
        log.info("audio_events.done", windows=len(energy), spikes=len(emphasis), peak=round(peak, 4))
        return {"energy": energy, "emphasis": emphasis, "laughs": []}
