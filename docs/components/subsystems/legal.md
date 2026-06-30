# Subsystem: Legal / Model Licensing

ReelForge code is **Apache-2.0**. Model *weights* have their own licenses and the
provider registry **refuses to load non-commercial weights by default**.

| Blocked by default (non-commercial) | Allowed substitute |
|---|---|
| pyannote/speaker-diarization-**3.1** | `pyannote-community-1` (CC-BY-4.0) or NeMo MSDD |
| **XTTS-v2** weights (CPML) | **CosyVoice2** (Apache-2.0) |
| **F5-TTS** (CC-BY-NC) | CosyVoice2 / Kokoro |
| **Flux.1-dev** (non-commercial) | **Flux.1-schnell** (Apache-2.0); Flux-dev only behind tenant opt-in |

Other concerns:
- **Music copyright / Content ID:** fingerprint-scan before publish; strip or swap to
  royalty-free (only Apache/CC0/CC sources in the registry).
- **Voice-clone consent:** require a `voice_ref` provenance flag; block unauthorized clones.
- **Stock/B-roll rights:** only Apache/CC0/Creative-Commons sources.
- **Generated-content disclosure:** respect platform labelling requirements.

A `LICENSE` allowlist is enforced in `providers/registry.py` (`_license_allowed`).
Tenants may opt into restricted weights only via an explicit feature flag.
