"""Provider registry: capability -> impl lookup with license-gating and
tiered graceful degradation.

- Providers register via ``@provider(meta)`` (entry-point style, in-process map).
- ``get(capability)`` returns the configured provider for the current Settings;
  if it's unhealthy/unavailable it falls back to the next tier and logs a warning.
- License-gating: any provider whose ``meta.license`` is non-commercial is REFUSED
  unless the tenant opted in (``feature_flags[<capability>_noncommercial]``).
- ``select_dryrun()`` forces the DryRun impl for every capability (Phase 0).

This is the plug-and-play seam: adding a real provider is (1) implement the
Protocol, (2) decorate with @provider, (3) set ``providers.<cap>="name"`` in TOML.
"""

from __future__ import annotations

from typing import Any

from reelforge.core.config import Settings
from reelforge.core.errors import ConfigError, ProviderError
from reelforge.core.logging import get_logger
from reelforge.providers.base import (
    ALLOWED_LICENSES_DEFAULT,
    NON_COMMERCIAL_LICENSES,
    Capability,
    License,
    ProviderMeta,
    Tier,
)
from reelforge.providers.dryrun import ALL_DRYRUN

log = get_logger("reelforge.providers")

# Global registry: capability -> { provider_name -> factory() }
_REGISTRY: dict[Capability, dict[str, Any]] = {cap: {} for cap in Capability}
_HEALTHY: set[str] = set()  # "cap:name" keys known healthy


def provider(meta: ProviderMeta):
    """Class decorator that registers a provider impl under its capability."""

    def deco(cls):
        cap_map = _REGISTRY.setdefault(meta.capability, {})
        if meta.name in cap_map:
            raise ConfigError(f"Duplicate provider '{meta.name}' for {meta.capability.value}")
        cap_map[meta.name] = cls
        # Attach meta to the class so callers/registry can read `inst.meta` uniformly.
        cls.meta = meta
        log.debug("provider.registered", capability=meta.capability.value, name=meta.name,
                  license=meta.license.value, tier=meta.tier.value)
        return cls

    return deco


# Register the DryRun providers (they don't use the decorator to keep them import-light).
def _register_dryrun() -> None:
    for cap, cls in ALL_DRYRUN.items():
        _REGISTRY.setdefault(cap, {})["dryrun"] = cls


# Auto-import real provider modules so their @provider decorators fire. Each import is
# cheap (heavy deps load lazily on first use); guarded so a missing optional dep can't
# crash the registry (that capability just falls back to DryRun).
def _register_real() -> None:
    for mod in (
        "reelforge.providers.asr_faster_whisper",
        "reelforge.providers.asr_groq",
        "reelforge.providers.vision_opencv",
        "reelforge.providers.llm_openai_compat",
        "reelforge.providers.diarization_pyannote",
        "reelforge.providers.audio_events_rms",
        "reelforge.providers.gen.tts_say",
        "reelforge.providers.gen.tts_elevenlabs",
        "reelforge.providers.gen.avatar_fal_omnihuman",
        "reelforge.providers.gen.avatar_sadtalker",
        "reelforge.providers.gen.avatar_character_ltx",
        "reelforge.providers.gen.avatar_ken_burns",
        "reelforge.providers.gen.image_gen_fal_flux",
        "reelforge.providers.gen.video_gen_seedance",
        "reelforge.providers.gen.tts_edge",
    ):
        try:
            __import__(mod)
        except Exception as e:  # noqa: BLE001
            log.debug("provider.module_unavailable", module=mod, error=str(e))


_register_dryrun()
_register_real()


def _license_allowed(meta: ProviderMeta, settings: Settings) -> bool:
    allowed = set(ALLOWED_LICENSES_DEFAULT)
    if meta.license in allowed:
        return True
    if meta.license in NON_COMMERCIAL_LICENSES:
        # Opt-in must come from the tenant's feature flags (set via bootstrap/config).
        flag = settings.tenant.__dict__.get(  # tenant model has no flags field; check env-style
            f"{meta.capability.value}_noncommercial"
        )
        if flag:
            return True
        log.warning("provider.license_blocked", provider=meta.name,
                    capability=meta.capability.value, license=meta.license.value)
        return False
    return False


class ProviderRegistry:
    """Resolves a provider instance for a capability given Settings."""

    def __init__(self, settings: Settings, tenant_id: str = "self") -> None:
        self.settings = settings
        self.tenant_id = tenant_id
        # Provider dry-run is decoupled from publishing dry-run (safety.dry_run).
        # dryrun_all forces every capability to DryRun; otherwise each capability
        # follows providers.<cap>. This lets Phase 1 run real ASR with dry-run posts.
        self.force_dryrun = bool(getattr(settings.providers, "dryrun_all", False))
        self._instances: dict[tuple[Capability, str], Any] = {}

    def _instantiate(self, cap: Capability, name: str) -> Any:
        cls = _REGISTRY[cap][name]
        # Providers that need tenant_id for media materialisation accept it in __init__.
        try:
            return cls(tenant_id=self.tenant_id)
        except TypeError:
            return cls()

    def get(self, capability: Capability) -> Any:
        if self.force_dryrun:
            return self._instantiate(capability, "dryrun")

        name = getattr(self.settings.providers, capability.value, "dryrun")
        cap_map = _REGISTRY.get(capability, {})
        if name not in cap_map:
            log.warning("provider.not_found_fallback", capability=capability.value, requested=name)
            name = "dryrun"

        # License gate + paid/opt-in gate.
        # (DryRun providers pass trivially; real providers are gated at import.)
        if name != "dryrun":
            inst = self._instantiate(capability, name)
            if not _license_allowed(inst.meta, self.settings):
                log.warning("provider.license_fallback_to_dryrun", capability=capability.value,
                            requested=name)
                return self._instantiate(capability, "dryrun")
            # Paid / opt-in providers (hosted generation) need generate.allow_paid=true.
            if getattr(inst.meta, "tier", None) == Tier.PAID or getattr(inst.meta, "requires_opt_in", False):
                if not getattr(self.settings.generate, "allow_paid", False):
                    log.info("provider.paid_not_allowed_fallback_dryrun",
                             capability=capability.value, requested=name,
                             hint="set REELFORGE__GENERATE__ALLOW_PAID=true + API token")
                    return self._instantiate(capability, "dryrun")
            return inst
        return self._instantiate(capability, "dryrun")

    def health(self) -> dict[str, str]:
        out = {}
        for cap in Capability:
            name = "dryrun" if self.force_dryrun else getattr(self.settings.providers, cap.value, "dryrun")
            out[f"{cap.value}:{name}"] = "ok" if name in _REGISTRY.get(cap, {}) else "missing"
        return out


# Convenience module-level accessor bound to process Settings.
_DEFAULT_REGISTRY: ProviderRegistry | None = None


def get_registry(settings: Settings | None = None, tenant_id: str = "self") -> ProviderRegistry:
    global _DEFAULT_REGISTRY
    if settings is None and _DEFAULT_REGISTRY is not None:
        return _DEFAULT_REGISTRY
    if settings is None:
        from reelforge.core.config import load_config

        settings = load_config()
    reg = ProviderRegistry(settings, tenant_id=tenant_id)
    _DEFAULT_REGISTRY = reg
    return reg


def reset_registry() -> None:
    global _DEFAULT_REGISTRY
    _DEFAULT_REGISTRY = None
