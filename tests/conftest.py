"""Shared test fixtures + environment isolation.

Each test runs against a fresh tmp data dir with the dryrun profile, so no real
models, posts, or network are touched. Singletons are reset before every test.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = REPO_ROOT / "config"


def pytest_configure(config):  # noqa: D401
    # Point ReelForge at the repo config + dryrun profile before any import uses it.
    os.environ["REELFORGE_CONFIG_DIR"] = str(CONFIG_DIR)
    os.environ.setdefault("REELFORGE_PROFILE", "dryrun")
    os.environ.setdefault("REELFORGE__SAFETY__DRY_RUN", "true")
    os.environ["REELFORGE_NO_DOTENV"] = "1"  # don't load real API keys during tests


@pytest.fixture(autouse=True)
def _isolate(tmp_path, monkeypatch):
    data = tmp_path / "data"
    (data / "assets").mkdir(parents=True)
    (data / "db").mkdir(parents=True)
    (data / "fileserver_public").mkdir(parents=True)

    monkeypatch.setenv("REELFORGE__PATHS__DATA_DIR", str(data))
    monkeypatch.setenv("REELFORGE__PATHS__ASSETS_DIR", str(data / "assets"))
    monkeypatch.setenv("REELFORGE__PATHS__DB_PATH", str(data / "db" / "test.db"))
    monkeypatch.setenv("REELFORGE__PATHS__FILESERVER_PUBLIC", str(data / "fileserver_public"))
    monkeypatch.setenv("REELFORGE__SAFETY__DRY_RUN", "true")

    # Reset all module-level singletons so they pick up the tmp paths.
    from reelforge.control.store import reset_job_store
    from reelforge.data.store import reset_asset_store
    from reelforge.providers.registry import reset_registry
    from reelforge.tenant.store import reset_tenant_store

    reset_asset_store()
    reset_tenant_store()
    reset_job_store()
    reset_registry()
    yield
    reset_asset_store()
    reset_tenant_store()
    reset_job_store()
    reset_registry()


@pytest.fixture
def sample_source(tmp_path) -> Path:
    """A small source file: a real 6s mp4 if ffmpeg is present, else a placeholder."""
    out = tmp_path / "sample.mp4"
    if shutil.which("ffmpeg"):
        subprocess.run(
            [
                "ffmpeg", "-y", "-loglevel", "error",
                "-f", "lavfi", "-i", "testsrc=size=640x480:rate=24:duration=6",
                "-f", "lavfi", "-i", "sine=frequency=440:duration=6",
                "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out),
            ],
            check=True,
            timeout=60,
        )
    else:
        out.write_bytes(b"placeholder-source-no-ffmpeg")
    return out


@pytest.fixture
def isolated_orchestrator():
    from reelforge.control.orchestrator import Orchestrator
    from reelforge.tenant.bootstrap import bootstrap_self_account
    from reelforge.tenant.store import get_tenant_store

    bootstrap_self_account(get_tenant_store())
    return Orchestrator()


@pytest.fixture
def local_orchestrator():
    """Orchestrator on the LOCAL profile: real providers where wired, dry-run publish."""
    from reelforge.control.orchestrator import Orchestrator
    from reelforge.core.config import load_config
    from reelforge.tenant.bootstrap import bootstrap_self_account
    from reelforge.tenant.store import get_tenant_store

    bootstrap_self_account(get_tenant_store())
    return Orchestrator(settings=load_config(profile="local"))


@pytest.fixture
def speech_source() -> Path:
    """Committed real-speech sample (16.9s) for testing real ASR."""
    p = REPO_ROOT / "tests" / "golden" / "sample_speech.mp4"
    if not p.exists():
        import pytest

        pytest.skip("tests/golden/sample_speech.mp4 missing")
    return p
