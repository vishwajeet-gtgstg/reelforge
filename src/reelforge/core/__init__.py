"""ReelForge core: shared types, IDs, errors, config, and logging.

This package has NO internal dependencies — everything else builds on it.
"""

from reelforge.core.config import Settings, load_config
from reelforge.core.errors import (
    AuthRequiredError,
    ConfigError,
    NonRetriableError,
    PolicyError,
    ProviderError,
    ReelForgeError,
    RetriableError,
)
from reelforge.core.ids import (
    asset_id_from_sha,
    channel_id,
    clip_id,
    job_id,
    new_id,
    reel_id,
    tenant_id,
)

__all__ = [
    "Settings",
    "load_config",
    "ReelForgeError",
    "ConfigError",
    "ProviderError",
    "RetriableError",
    "NonRetriableError",
    "PolicyError",
    "AuthRequiredError",
    "new_id",
    "job_id",
    "clip_id",
    "reel_id",
    "channel_id",
    "tenant_id",
    "asset_id_from_sha",
]
