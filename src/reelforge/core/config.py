"""Configuration: TOML defaults layered with env overrides.

Resolution order (later wins):
  1. config/base.toml
  2. config/<profile>.toml        (profile = "local" | "dryrun" | ...)
  3. REELFORGE__SECTION__KEY env   (double-underscore -> nested)

Env overrides let us keep secrets out of TOML and toggle behaviour per machine.
"""

from __future__ import annotations

import os
import tomllib
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from reelforge.core.errors import ConfigError


class SafetySettings(BaseModel):
    # Phase 0 invariant: dry-run is the default. Turning it off requires an explicit
    # per-Job auto_publish flag AND a green safety gate (see control/fsm.py).
    dry_run: bool = True
    auto_publish: bool = False
    # Phase 5.3 safety gate (applies to REAL publish only):
    cadence_max_per_day: int = 4        # per channel+platform; avoids behavior flags
    cadence_min_gap_minutes: int = 15   # min spacing between posts
    duplicate_window_hours: int = 24    # never repost the same reel within this window
    banned_patterns: list[str] = Field(default_factory=list)  # substrings blocked in caption/hook/CTA


class PathsSettings(BaseModel):
    data_dir: Path = Path("./data")
    assets_dir: Path = Path("./data/assets")
    db_path: Path = Path("./data/db/reelforge.db")
    fileserver_public: Path = Path("./data/fileserver_public")


class ControlSettings(BaseModel):
    # M3 laptop guardrails (defaults, not options — see docs/components/subsystems/control_plane.md)
    max_concurrent_jobs: int = 2
    big_slots: int = 1
    disk_watermark_gb: int = 20
    job_wall_clock_minutes: int = 60
    job_cost_ceiling_usd: float = 5.0


class TenantSettings(BaseModel):
    master_key: str = "dev-insecure-change-me"


class ProvidersSettings(BaseModel):
    # Force EVERY capability to its DryRun impl regardless of per-capability config.
    # Decoupled from safety.dry_run (which controls PUBLISHING) so you can run real
    # providers while still dry-running posts — exactly what Phase 1 needs.
    dryrun_all: bool = False
    # capability -> provider name. Overridden per-profile/tenant.
    asr: str = "dryrun"
    diarization: str = "dryrun"
    active_speaker: str = "dryrun"
    vision: str = "dryrun"
    audio_events: str = "dryrun"
    llm: str = "dryrun"
    embedding: str = "dryrun"
    image_gen: str = "dryrun"
    tts: str = "dryrun"
    video_gen: str = "dryrun"
    avatar: str = "dryrun"
    # Per-provider tuning tables (free-form; read by each provider impl). TOML tables
    # like [providers.asr_faster_whisper] land here as dicts.
    asr_faster_whisper: dict[str, Any] = Field(default_factory=dict)
    llm_openai_compat: dict[str, Any] = Field(default_factory=dict)


class FileserverSettings(BaseModel):
    host: str = "127.0.0.1"
    port: int = 7099
    public_base_url: str = ""  # set to a cloudflared/ngrok URL for IG dev fetch


class HostedSettings(BaseModel):
    """Token env-var names + polling for hosted generation APIs (Replicate/fal/...)."""
    replicate_token_env: str = "REPLICATE_API_TOKEN"
    fal_key_env: str = "FAL_KEY"
    elevenlabs_token_env: str = "ELEVENLABS_API_KEY"
    runway_token_env: str = "RUNWAY_API_KEY"
    heygen_token_env: str = "HEYGEN_API_KEY"
    poll_interval_s: float = 5.0
    webhook_base_url: str = ""   # G5; empty => G1 blocking poll


class AutomationSettings(BaseModel):
    """Autonomous daily-loop knobs (control/automation.py).

    Conservative by default: the loop starts at `start_cadence_per_day`, ramps toward
    `target_cadence_per_day` only after `ramp_clean_days_required` consecutive clean days,
    and auto-pauses after `pause_after_failures` failures in a row (or any restriction-
    signal error). Tuned to avoid re-triggering platform automation flags.
    """
    enabled: bool = True                 # master kill-switch (env: REELFORGE__AUTOMATION__ENABLED)
    start_cadence_per_day: int = 2       # posts/day at ramp start
    target_cadence_per_day: int = 6      # posts/day ramp goal
    ramp_clean_days_required: int = 7    # clean days before +cadence_increment
    cadence_increment: int = 1           # +posts/day per clean window
    min_gap_minutes: int = 90            # human-like spacing the loop enforces between cycles
    jitter_minutes: int = 25             # random timing jitter added per cycle
    pause_after_failures: int = 3        # consecutive failures before auto-pause
    content_mix: str = "alternate"       # alternate | mashup | generate
    cloudflared_bin: str = "cloudflared"
    fileserver_port: int = 7099
    # Channel branding hook: written as a prominent overlay AND spoken (TTS) at the start of
    # every reel, so the catchphrase repeats and builds brand recall. Empty = off.
    hook_text: str = ""


class GenerateSettings(BaseModel):
    enabled: bool = True
    # Master switch for PAID / requires_opt_in generation providers. False (default) =>
    # the registry falls every generation capability back to DryRun (zero spend).
    allow_paid: bool = False
    default_cost_ceiling_usd: float = 3.0
    avatar_face_asset_id: str = ""   # channel base face (consent=owner); G2
    music_asset_id: str = ""         # optional royalty-free bed; G6
    target_durations_ms: list[int] = Field(default_factory=lambda: [30000, 45000, 60000])
    step_timeout_s: int = 300
    hosted: HostedSettings = HostedSettings()
    # Per-model config: name -> {provider, endpoint, version, price_*, max_duration_s, ...}
    models: dict[str, dict[str, Any]] = Field(default_factory=dict)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="REELFORGE__", env_nested_delimiter="__",
                                      extra="ignore")

    safety: SafetySettings = SafetySettings()
    paths: PathsSettings = PathsSettings()
    control: ControlSettings = ControlSettings()
    tenant: TenantSettings = TenantSettings()
    providers: ProvidersSettings = ProvidersSettings()
    fileserver: FileserverSettings = FileserverSettings()
    generate: GenerateSettings = GenerateSettings()
    automation: AutomationSettings = AutomationSettings()
    profile: str = "dryrun"


def _deep_merge(base: dict, override: dict) -> dict:
    out = dict(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def _read_toml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        with path.open("rb") as f:
            return tomllib.load(f)
    except Exception as e:  # noqa: BLE001
        raise ConfigError(f"Failed to read TOML config {path}: {e}") from e


def _env_overrides() -> dict[str, Any]:
    """Collect REELFORGE__SECTION__KEY into a nested dict."""
    out: dict[str, Any] = {}
    for key, value in os.environ.items():
        if not key.startswith("REELFORGE__"):
            continue
        parts = key.split("__")[1:]  # drop REELFORGE
        if not parts:
            continue
        # Pydantic bool/int coercion happens at validate time; keep strings here.
        d = out
        for p in parts[:-1]:
            d = d.setdefault(p.lower(), {})
        d[parts[-1].lower()] = value
    return out


def _load_dotenv():
    """Load a .env file (KEY=VALUE) from the cwd into os.environ if present. Simple parser —
    no quoting/escaping beyond stripping; comments and blanks skipped. Lets you keep all
    keys in one gitignored file without a python-dotenv dependency.
    Skipped during tests (REELFORGE_NO_DOTENV=1) so real keys don't leak into unit tests."""
    if os.environ.get("REELFORGE_NO_DOTENV"):
        return
    env_path = Path(".env")
    if not env_path.exists():
        return
    for line in env_path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        if key and key not in os.environ:  # don't override real env vars
            os.environ[key] = value


def load_config(
    profile: str | None = None,
    config_dir: Path | str | None = None,
) -> Settings:
    """Load merged config. ``profile`` defaults to the env profile or "dryrun"."""
    if config_dir is None:
        # config/ lives next to the project root (cwd when running the CLI).
        config_dir = Path(os.environ.get("REELFORGE_CONFIG_DIR", "./config"))
    config_dir = Path(config_dir)

    # Load .env FIRST so REELFORGE_PROFILE and REELFORGE__* keys defined there are visible
    # before we pick the profile and collect env overrides (otherwise a profile set in .env
    # is silently ignored — the profile was read before .env was parsed).
    _load_dotenv()

    if profile is None:
        profile = os.environ.get("REELFORGE_PROFILE", "dryrun")

    merged: dict[str, Any] = {"profile": profile}
    merged = _deep_merge(merged, _read_toml(config_dir / "base.toml"))
    merged = _deep_merge(merged, _read_toml(config_dir / "generate.toml"))  # generation subsystem (always)
    merged = _deep_merge(merged, _read_toml(config_dir / f"{profile}.toml"))
    merged = _deep_merge(merged, _env_overrides())

    try:
        return Settings.model_validate(merged)
    except Exception as e:  # noqa: BLE001
        raise ConfigError(f"Invalid configuration: {e}") from e
