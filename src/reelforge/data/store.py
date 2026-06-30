"""AssetStore: content-addressed storage for all media.

- ``asset_id == sha256(file bytes)`` — identical inputs dedupe automatically.
- Storage is namespaced by tenant for isolation (``<assets_dir>/<tenant_id>/<sha[:2]>/<sha>``).
- ``signed_url(public=True)`` produces a fetchable URL. Locally this is materialised
  into the fileserver's public dir under an unguessable token (TTL); in production an
  S3/R2 presigned URL replaces this with the SAME interface (swap the impl).

Phase 0 ships LocalAssetStore. S3AssetStore/R2AssetStore are a later, interface-identical
swap (see docs/components/subsystems/data_plane.md).
"""

from __future__ import annotations

import secrets
import shutil
from pathlib import Path
from typing import Protocol

from reelforge.core.ids import sha256_file
from reelforge.core.types import AssetRef


class AssetStore(Protocol):
    def put(
        self,
        local_path: Path | str,
        *,
        tenant_id: str,
        kind: str,
        mime: str = "application/octet-stream",
        original_name: str = "",
        duration_ms: int | None = None,
        width: int | None = None,
        height: int | None = None,
        move: bool = False,
    ) -> AssetRef:
        ...

    def put_bytes(
        self,
        data: bytes,
        *,
        tenant_id: str,
        kind: str,
        mime: str,
        original_name: str = "",
    ) -> AssetRef:
        ...

    def get_local(self, asset_id: str, tenant_id: str) -> Path: ...

    def exists(self, asset_id: str, tenant_id: str) -> bool: ...

    def signed_url(
        self, asset_id: str, *, tenant_id: str, ttl_seconds: int = 3600, public: bool = False
    ) -> str: ...

    def delete(self, asset_id: str, tenant_id: str) -> None: ...


class LocalAssetStore:
    """Content-addressed store on the local filesystem, namespaced by tenant."""

    def __init__(
        self,
        assets_dir: Path | str,
        *,
        public_dir: Path | str | None = None,
        public_base_url: str = "",
    ) -> None:
        self.assets_dir = Path(assets_dir)
        self.assets_dir.mkdir(parents=True, exist_ok=True)
        self.public_dir = Path(public_dir) if public_dir else None
        if self.public_dir:
            self.public_dir.mkdir(parents=True, exist_ok=True)
        self.public_base_url = public_base_url.rstrip("/")
        # token -> (asset_path, filename) for signed public URLs (in-memory; dev only)
        self._tokens: dict[str, tuple[Path, str]] = {}

    def _path_for(self, asset_id: str, tenant_id: str) -> Path:
        return self.assets_dir / tenant_id / asset_id[:2] / asset_id

    def put(
        self,
        local_path: Path | str,
        *,
        tenant_id: str,
        kind: str,
        mime: str = "application/octet-stream",
        original_name: str = "",
        duration_ms: int | None = None,
        width: int | None = None,
        height: int | None = None,
        move: bool = False,
    ) -> AssetRef:
        src = Path(local_path)
        asset_id = sha256_file(src)
        dest = self._path_for(asset_id, tenant_id)
        if not dest.exists():
            dest.parent.mkdir(parents=True, exist_ok=True)
            if move:
                shutil.move(str(src), str(dest))
            else:
                shutil.copy2(str(src), str(dest))
        size = dest.stat().st_size
        return AssetRef(
            asset_id=asset_id,
            tenant_id=tenant_id,
            kind=kind,
            mime=mime,
            size_bytes=size,
            original_name=original_name or src.name,
            uri=f"asset://{asset_id}",
            duration_ms=duration_ms,
            width=width,
            height=height,
        )

    def put_bytes(
        self,
        data: bytes,
        *,
        tenant_id: str,
        kind: str,
        mime: str,
        original_name: str = "",
    ) -> AssetRef:
        from reelforge.core.ids import sha256_bytes

        asset_id = sha256_bytes(data)
        dest = self._path_for(asset_id, tenant_id)
        if not dest.exists():
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
        return AssetRef(
            asset_id=asset_id,
            tenant_id=tenant_id,
            kind=kind,
            mime=mime,
            size_bytes=len(data),
            original_name=original_name,
            uri=f"asset://{asset_id}",
        )

    def get_local(self, asset_id: str, tenant_id: str) -> Path:
        p = self._path_for(asset_id, tenant_id)
        if not p.exists():
            raise FileNotFoundError(f"asset {asset_id} not found for tenant {tenant_id}")
        return p

    def exists(self, asset_id: str, tenant_id: str) -> bool:
        return self._path_for(asset_id, tenant_id).exists()

    def signed_url(
        self, asset_id: str, *, tenant_id: str, ttl_seconds: int = 3600, public: bool = False
    ) -> str:
        if not public:
            return f"asset://{asset_id}"
        if self.public_dir is None:
            raise RuntimeError("No public_dir configured for public signed URLs")
        # Materialise into the fileserver public dir under an unguessable token.
        src = self.get_local(asset_id, tenant_id)
        token = secrets.token_urlsafe(16)
        ext = "".join(src.suffixes)
        public_name = f"{token}{ext}"
        link = self.public_dir / public_name
        if not link.exists():
            shutil.copy2(str(src), str(link))
        self._tokens[token] = (src, src.name)
        if self.public_base_url:
            return f"{self.public_base_url}/{public_name}"
        return f"/{public_name}"

    def delete(self, asset_id: str, tenant_id: str) -> None:
        p = self._path_for(asset_id, tenant_id)
        if p.exists():
            p.unlink()


_DEFAULT: AssetStore | None = None


def get_asset_store() -> AssetStore:
    """Lazy singleton wired from Settings (constructed once per process)."""
    global _DEFAULT
    if _DEFAULT is not None:
        return _DEFAULT
    from reelforge.core.config import load_config

    s = load_config()
    _DEFAULT = LocalAssetStore(
        assets_dir=s.paths.assets_dir,
        public_dir=s.paths.fileserver_public,
        public_base_url=s.fileserver.public_base_url,
    )
    return _DEFAULT


def reset_asset_store() -> None:
    """Clear the cached singleton (used by tests to re-point at an isolated store)."""
    global _DEFAULT
    _DEFAULT = None
