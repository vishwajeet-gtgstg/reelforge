"""Data plane: content-addressed asset store.

Media is NEVER passed inline between agents — it lives here and is referenced by
AssetRef.uri (``asset://<asset_id>`` internally; signed ``https://`` only when a
platform like Instagram must fetch it). See docs/components/subsystems/data_plane.md.
"""

from reelforge.data.store import AssetStore, LocalAssetStore, get_asset_store

__all__ = ["AssetStore", "LocalAssetStore", "get_asset_store"]
