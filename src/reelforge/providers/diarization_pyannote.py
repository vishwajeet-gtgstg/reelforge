"""Real diarization provider: pyannote-audio (community-1, CC-BY-4.0).

Speaker separation for multi-speaker content (interviews/podcasts). HF-gated: needs
HF_TOKEN + the model terms accepted at huggingface.co/pyannote/speaker-diarization-community-1.
Graceful fallback: with no token / model unavailable, returns a single SPEAKER_00 so the
pipeline never breaks (the DryRun provider is used in dryrun_all mode).

NEVER pyannote/speaker-diarization-3.1 (non-commercial) — registry-blocked. community-1 is
CC-BY-4.0 (allowed).
"""

from __future__ import annotations

import os

from reelforge.core.logging import get_logger
from reelforge.core.types import Diarization
from reelforge.providers.base import Capability, DiarizationProvider, License, ProviderMeta, Tier
from reelforge.providers.registry import provider

log = get_logger("reelforge.providers.diarization")

_MODEL = "pyannote/speaker-diarization-community-1"


@provider(ProviderMeta(
    name="pyannote", capability=Capability.DIARIZATION, license=License.CC_BY_4_0,
    tier=Tier.LOCAL, cost_usd_per_call_max=0.0, timeout_seconds=600, max_concurrency=1,
))
class PyannoteDiarization:
    """pyannote-audio speaker diarization -> Diarization(speakers, turns)."""

    def __init__(self, tenant_id: str = "self") -> None:
        self.tenant_id = tenant_id
        self._pipe = None

    def _load(self):
        if self._pipe is None:
            from pyannote.audio import Pipeline

            token = os.environ.get("HF_TOKEN", "")
            if not token:
                raise RuntimeError("HF_TOKEN not set (accept terms at huggingface.co/" + _MODEL + ")")
            log.info("diarization.load", model=_MODEL)
            self._pipe = Pipeline.from_pretrained(_MODEL, use_auth_token=token)
        return self._pipe

    def diarize(self, audio) -> Diarization:
        from reelforge.data.store import get_asset_store

        try:
            path = get_asset_store().get_local(audio.asset_id, self.tenant_id)
            pipe = self._load()
            # pyannote needs a wav; ingestion already extracts 16k mono wav.
            diarization = pipe(str(path), num_speakers=None)
        except Exception as e:  # noqa: BLE001  (no token / model unavailable -> single speaker)
            log.warning("diarization.fallback_single_speaker", error=str(e))
            return Diarization(speakers=["SPEAKER_00"])

        turns: list[tuple[int, int, str]] = []
        speakers: set[str] = set()
        for turn, _, speaker in diarization.itertracks(yield_label=True):
            s = int(turn.start * 1000)
            e = int(turn.end * 1000)
            if e > s:
                turns.append((s, e, speaker))
                speakers.add(speaker)
        # Stable speaker ordering
        spk = sorted(speakers) or ["SPEAKER_00"]
        log.info("diarization.done", speakers=len(spk), turns=len(turns))
        return Diarization(speakers=spk, turns=turns)
