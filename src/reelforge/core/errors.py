"""Exception hierarchy.

The orchestrator's retry policy keys off these:
- ``RetriableError``     -> exponential backoff + jitter, retry up to N
- ``NonRetriableError``  -> fail the step immediately (logic/contract violation)
- ``PolicyError``        -> Job -> REJECTED (safety/quota/policy gate)
- ``AuthRequiredError``  -> Job -> INPUT_REQUIRED(AUTH) (OAuth refresh failed)
"""

from __future__ import annotations


class ReelForgeError(Exception):
    """Base for all ReelForge errors."""


class ConfigError(ReelForgeError):
    """Misconfiguration (missing key, unreadable TOML, bad path)."""


class ProviderError(ReelForgeError):
    """A provider call failed (network, model, upstream)."""


class RetriableError(ProviderError):
    """Transient failure — the orchestrator will retry with backoff."""


class NonRetriableError(ProviderError):
    """Permanent failure for this input — do not retry (bad media, contract)."""


class PolicyError(ReelForgeError):
    """A safety/quota/licensing gate failed — Job moves to REJECTED."""


class AuthRequiredError(ReelForgeError):
    """An OAuth token could not be refreshed — Job pauses for re-auth."""


class ContractError(NonRetriableError):
    """An A2A Part/Artifact did not match the expected contract/schema."""
