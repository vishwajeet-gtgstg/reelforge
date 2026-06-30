# Subsystem: Multi-Tenant

**Files:** `src/reelforge/tenant/` (`models.py`, `store.py`, `crypto.py`, `bootstrap.py`)

Entities: `Tenant, User, Channel, OAuthToken, PlatformConnection` (+ Job/Reel/Post in
control). Every table carries `tenant_id`; every query scopes by it (RLS-ready for
Postgres in Phase 7). Dev uses stdlib `sqlite3` (no ORM yet) — the store interface is
stable so SQLAlchemy/Alembic replace it later unchanged.

- **Isolation:** `tenant_id` predicate everywhere; assets namespaced by tenant.
- **OAuth crypto:** access/refresh tokens AES-GCM encrypted at rest (HKDF-derived
  per-tenant KEK from `REELFORGE__TENANT__MASTER_KEY`). Refresh handled centrally/lazily
  (tokens expiring <5min are refreshed at call time); on refresh failure → `status=expired`
  → Job `INPUT_REQUIRED(AUTH_REQUIRED)`. Short-lived access tokens limit blast radius.
- **Bootstrap account:** `bootstrap --self` seeds `tenant=self` with YouTube + Instagram
  channels (PENDING, empty tokens). This is the testing account.
- **Quota tracking:** `PlatformConnection.quota_used_today` + `quota_reset_at_utc`.
- **Scaling:** per-tenant concurrency budget + fair scheduler (Phase 7) so one noisy
  tenant can't starve others. Webhooks verify `Authorization` (no spoofing).
