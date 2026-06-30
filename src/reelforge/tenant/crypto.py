"""Token at-rest encryption.

Uses AES-GCM via ``cryptography`` (added in Phase 5 when real OAuth lands). In
Phase 0 the bootstrap account stores EMPTY tokens, so this module is not exercised;
the import is lazy and only raises if you try to encrypt real secrets without the
library installed.

Design (Phase 5): a master key (REELFORGE__TENANT__MASTER_KEY) is HKDF-derived
per-tenant into a KEK; access/refresh tokens are AES-GCM encrypted with a random
nonce per record. Short-lived access tokens limit blast radius if a token leaks.
"""

from __future__ import annotations

import base64
import hashlib
import os

from reelforge.core.errors import ConfigError


def _derive_key(master_key: str, tenant_id: str) -> bytes:
    # HKDF-ish: domain-separate per tenant. (Phase 5 swaps in cryptography.hazmat HKDF.)
    return hashlib.sha256(f"reelforge:{tenant_id}:{master_key}".encode()).digest()


def encrypt(plaintext: str, *, master_key: str, tenant_id: str) -> str:
    if not plaintext:
        return ""
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    except ImportError as e:  # pragma: no cover
        raise ConfigError(
            "Token encryption requires the 'cryptography' package (install with: "
            "uv sync --extra serve or uv pip install cryptography). Phase 0 stores "
            "no real tokens, so this is only needed once OAuth is wired."
        ) from e
    key = _derive_key(master_key, tenant_id)
    nonce = os.urandom(12)
    ct = AESGCM(key).encrypt(nonce, plaintext.encode(), None)
    return base64.b64encode(nonce + ct).decode()


def decrypt(blob: str, *, master_key: str, tenant_id: str) -> str:
    if not blob:
        return ""
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    except ImportError as e:  # pragma: no cover
        raise ConfigError("Token decryption requires the 'cryptography' package.") from e
    raw = base64.b64decode(blob)
    nonce, ct = raw[:12], raw[12:]
    key = _derive_key(master_key, tenant_id)
    return AESGCM(key).decrypt(nonce, ct, None).decode()
