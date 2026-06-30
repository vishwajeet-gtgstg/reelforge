# Subsystem: Data Plane

**Files:** `src/reelforge/data/` (`store.py`, `media.py`)

Content-addressed asset store. `asset_id == sha256(bytes)`; tenant-namespaced
(`data/assets/<tenant>/<sha[:2]>/<sha>`). Identical inputs dedupe automatically.

- `AssetStore` Protocol: `put / put_bytes / get_local / exists / signed_url / delete`.
- `LocalAssetStore` now → `S3AssetStore`/`R2AssetStore` later, **same interface**.
- Media passed between agents by URI: `asset://<id>` (internal) or signed `https://`
  (only when crossing a trust boundary — e.g., Instagram fetches server-side).
- `signed_url(public=True)` materialises into `data/fileserver_public/<token>` (dev,
  behind cloudflared) or a presigned URL (prod).
- `media.py`: guarded ffprobe helpers (duration/dimensions); never hard-fail if absent.
- **Generation-loss discipline:** one normalized master; every render from the master;
  final reel encoded once (H.264 high@4.2, yuv420p, +faststart, -14 LUFS).
- `dedupe_key = sha256(input_refs + provider_version + config_hash)` on derived artifacts.

Scaling: presigned URLs remove the fileserver bottleneck; content addressing means any
node serves any asset. R2 preferred (egress-free).
