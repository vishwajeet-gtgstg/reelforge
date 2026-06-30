"""Multi-tenant layer: entities, isolation, OAuth token storage, bootstrap account.

Every table carries ``tenant_id`` and every query scopes by it (RLS-ready for
Postgres in Phase 7). Dev uses stdlib ``sqlite3`` (no ORM yet) — the store
interface is stable so SQLAlchemy/Alembic can replace it later unchanged.
"""

from reelforge.tenant.bootstrap import bootstrap_self_account
from reelforge.tenant.models import (
    Channel,
    OAuthToken,
    PlatformConnection,
    Tenant,
    User,
)
from reelforge.tenant.store import TenantStore, get_tenant_store

__all__ = [
    "Tenant",
    "User",
    "Channel",
    "OAuthToken",
    "PlatformConnection",
    "TenantStore",
    "get_tenant_store",
    "bootstrap_self_account",
]
