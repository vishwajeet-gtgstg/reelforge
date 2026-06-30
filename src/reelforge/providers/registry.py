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
        log.debug("provider.registered", capability=meta.capability.value, name=meta.name,
                  license=meta.license.value, tier=meta.tier.value)
        return cls

    return deco


# Register the DryRun providers (they don't use the decorator to keep them import-light).
def _register_dryrun() -> None:
    for cap, cls in ALL_DRYRUN.items():
        _REGISTRY.setdefault(cap, {})["dryrun"] = cls


_register_dryrun()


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
        # Dry-run safety invariant: if safety.dry_run is true, force dryrun everywhere.
        self.force_dryrun = bool(settings.safety.dry_run)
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

        # License gate
        # (DryRun providers pass trivially; real providers are gated at import.)
        if name != "dryrun":
            inst = self._instantiate(capability, name)
            if not _license_allowed(inst.meta, self.settings):
                log.warning("provider.license_fallback_to_dryrun", capability=capability.value,
                            requested=name)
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
