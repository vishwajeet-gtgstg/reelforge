"""Identifier generation.

`asset_id` is content-addressed (== sha256 hex). All other ids are prefixed
URL-safe random tokens so they are grep-friendly and unguessable in logs/URIs.
"""

from __future__ import annotations

import hashlib
import secrets


def new_id(prefix: str) -> str:
    """Return a prefixed, URL-safe random id, e.g. ``job_aB3x...``."""
    return f"{prefix}_{secrets.token_urlsafe(12)}"


def job_id() -> str:
    return new_id("job")


def clip_id() -> str:
    return new_id("clip")


def reel_id() -> str:
    return new_id("reel")


def channel_id() -> str:
    return new_id("chn")


def tenant_id() -> str:
    return new_id("tnt")


def post_id() -> str:
    return new_id("post")


def token_id() -> str:
    return new_id("tok")


def task_id() -> str:
    return new_id("tsk")


def asset_id_from_sha(sha256_hex: str) -> str:
    """Asset ids ARE their content hash (content-addressed storage)."""
    return sha256_hex


def sha256_file(path) -> str:
    """Stream-hash a file and return its hex digest (used for content addressing)."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
