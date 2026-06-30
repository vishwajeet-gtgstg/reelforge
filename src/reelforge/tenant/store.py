"""SQLite-backed tenant store (stdlib sqlite3; no ORM yet).

Keeps the store interface narrow and stable so SQLAlchemy/Postgres can replace the
backend in Phase 7 without changing call sites. Every row is scoped by tenant_id.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from typing import Any

from reelforge.core.config import Settings
from reelforge.core.ids import channel_id, new_id, tenant_id, token_id
from reelforge.tenant.models import (
    Channel,
    ConnStatus,
    OAuthToken,
    PlatformConnection,
    Plan,
    Tenant,
    User,
)

_LOCK = threading.Lock()


class TenantStore:
    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with _LOCK, self._conn:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS tenants (
                    tenant_id TEXT PRIMARY KEY, name TEXT, plan TEXT,
                    feature_flags TEXT, created_at TEXT
                );
                CREATE TABLE IF NOT EXISTS users (
                    user_id TEXT PRIMARY KEY, tenant_id TEXT, email TEXT,
                    display_name TEXT, created_at TEXT
                );
                CREATE TABLE IF NOT EXISTS channels (
                    channel_id TEXT PRIMARY KEY, tenant_id TEXT, name TEXT,
                    platform TEXT, external_id TEXT, timezone TEXT, bio_link TEXT,
                    profile_meta TEXT, created_at TEXT
                );
                CREATE TABLE IF NOT EXISTS oauth_tokens (
                    token_id TEXT PRIMARY KEY, tenant_id TEXT, channel_id TEXT,
                    provider TEXT, access_token_enc TEXT, refresh_token_enc TEXT,
                    expires_at TEXT, scopes TEXT, refreshed_at TEXT
                );
                CREATE TABLE IF NOT EXISTS platform_connections (
                    conn_id TEXT PRIMARY KEY, channel_id TEXT, tenant_id TEXT,
                    platform TEXT, status TEXT, app_review_state TEXT,
                    quota_used_today INTEGER, quota_reset_at_utc TEXT,
                    oauth_token_id TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_channels_tenant ON channels(tenant_id);
                CREATE INDEX IF NOT EXISTS idx_conns_tenant ON platform_connections(tenant_id);
                """
            )

    # --- tenants ---------------------------------------------------------- #
    def upsert_tenant(self, t: Tenant) -> None:
        with _LOCK, self._conn:
            self._conn.execute(
                "INSERT OR REPLACE INTO tenants VALUES (?,?,?,?,?)",
                (t.tenant_id, t.name, t.plan.value, json.dumps(t.feature_flags),
                 t.created_at.isoformat()),
            )

    def get_tenant(self, tenant_id_: str) -> Tenant | None:
        row = self._conn.execute(
            "SELECT * FROM tenants WHERE tenant_id=?", (tenant_id_,)
        ).fetchone()
        if not row:
            return None
        return Tenant(
            tenant_id=row["tenant_id"], name=row["name"], plan=Plan(row["plan"]),
            feature_flags=json.loads(row["feature_flags"] or "{}"),
            created_at=row["created_at"],
        )

    # --- users ------------------------------------------------------------ #
    def upsert_user(self, u: User) -> None:
        with _LOCK, self._conn:
            self._conn.execute(
                "INSERT OR REPLACE INTO users VALUES (?,?,?,?,?)",
                (u.user_id, u.tenant_id, u.email, u.display_name, u.created_at.isoformat()),
            )

    # --- channels --------------------------------------------------------- #
    def upsert_channel(self, c: Channel) -> None:
        with _LOCK, self._conn:
            self._conn.execute(
                "INSERT OR REPLACE INTO channels VALUES (?,?,?,?,?,?,?,?,?)",
                (c.channel_id, c.tenant_id, c.name, c.platform, c.external_id,
                 c.timezone, c.bio_link, json.dumps(c.profile_meta), c.created_at.isoformat()),
            )

    def list_channels(self, tenant_id_: str) -> list[Channel]:
        rows = self._conn.execute(
            "SELECT * FROM channels WHERE tenant_id=?", (tenant_id_,)
        ).fetchall()
        return [
            Channel(
                channel_id=r["channel_id"], tenant_id=r["tenant_id"], name=r["name"],
                platform=r["platform"], external_id=r["external_id"], timezone=r["timezone"],
                bio_link=r["bio_link"], profile_meta=json.loads(r["profile_meta"] or "{}"),
                created_at=r["created_at"],
            )
            for r in rows
        ]

    # --- oauth tokens ----------------------------------------------------- #
    def upsert_token(self, t: OAuthToken) -> None:
        with _LOCK, self._conn:
            self._conn.execute(
                "INSERT OR REPLACE INTO oauth_tokens VALUES (?,?,?,?,?,?,?,?,?)",
                (t.token_id, t.tenant_id, t.channel_id, t.provider,
                 t.access_token_enc, t.refresh_token_enc,
                 t.expires_at.isoformat() if t.expires_at else None,
                 json.dumps(t.scopes),
                 t.refreshed_at.isoformat() if t.refreshed_at else None),
            )

    # --- oauth tokens ----------------------------------------------------- #
    def get_token(self, token_id: str) -> OAuthToken | None:
        row = self._conn.execute(
            "SELECT * FROM oauth_tokens WHERE token_id=?", (token_id,)
        ).fetchone()
        if not row:
            return None
        return OAuthToken(
            token_id=row["token_id"], tenant_id=row["tenant_id"], channel_id=row["channel_id"],
            provider=row["provider"], access_token_enc=row["access_token_enc"],
            refresh_token_enc=row["refresh_token_enc"],
            expires_at=row["expires_at"],
            scopes=json.loads(row["scopes"] or "[]"),
            refreshed_at=row["refreshed_at"],
        )

    def token_for_connection(self, conn) -> OAuthToken | None:
        return self.get_token(conn.oauth_token_id) if conn else None
    def upsert_connection(self, c: PlatformConnection) -> None:
        with _LOCK, self._conn:
            self._conn.execute(
                "INSERT OR REPLACE INTO platform_connections VALUES (?,?,?,?,?,?,?,?,?)",
                (c.conn_id, c.channel_id, c.tenant_id, c.platform, c.status.value,
                 c.app_review_state, c.quota_used_today,
                 c.quota_reset_at_utc.isoformat() if c.quota_reset_at_utc else None,
                 c.oauth_token_id),
            )

    def list_connections(self, tenant_id_: str) -> list[PlatformConnection]:
        rows = self._conn.execute(
            "SELECT * FROM platform_connections WHERE tenant_id=?", (tenant_id_,)
        ).fetchall()
        return [
            PlatformConnection(
                conn_id=r["conn_id"], channel_id=r["channel_id"], tenant_id=r["tenant_id"],
                platform=r["platform"], status=ConnStatus(r["status"]),
                app_review_state=r["app_review_state"], quota_used_today=r["quota_used_today"],
                oauth_token_id=r["oauth_token_id"],
            )
            for r in rows
        ]

    def close(self) -> None:
        self._conn.close()


_DEFAULT: TenantStore | None = None


def get_tenant_store(settings: Settings | None = None) -> TenantStore:
    global _DEFAULT
    if _DEFAULT is not None:
        return _DEFAULT
    from reelforge.core.config import load_config

    if settings is None:
        settings = load_config()
    _DEFAULT = TenantStore(settings.paths.db_path)
    return _DEFAULT


def reset_tenant_store() -> None:
    global _DEFAULT
    _DEFAULT = None
