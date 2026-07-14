"""SQLite-backed tenant store (stdlib sqlite3; no ORM yet).

Keeps the store interface narrow and stable so SQLAlchemy/Postgres can replace the
backend in Phase 7 without changing call sites. Every row is scoped by tenant_id.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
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
from reelforge.core.types import ChannelProfile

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
                CREATE TABLE IF NOT EXISTS posts (
                    post_id TEXT PRIMARY KEY, tenant_id TEXT, channel_id TEXT,
                    platform TEXT, reel_sha256 TEXT, external_id TEXT, posted_at TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_posts_tenant_platform ON posts(tenant_id, platform);
                CREATE TABLE IF NOT EXISTS channel_profiles (
                    channel_id TEXT PRIMARY KEY, tenant_id TEXT, version INTEGER,
                    profile TEXT, trained_at TEXT
                );
                CREATE TABLE IF NOT EXISTS posted_trends (
                    tenant_id TEXT, trend_key TEXT, pipeline TEXT, combo TEXT,
                    job_id TEXT, posted_at TEXT,
                    PRIMARY KEY (tenant_id, trend_key)
                );
                CREATE INDEX IF NOT EXISTS idx_posted_trends_tenant ON posted_trends(tenant_id);
                CREATE TABLE IF NOT EXISTS automation_state (
                    tenant_id TEXT PRIMARY KEY, current_cadence INTEGER,
                    clean_days INTEGER, consecutive_failures INTEGER,
                    paused INTEGER, paused_reason TEXT, last_cycle_at TEXT,
                    last_success_at TEXT, next_pipeline TEXT, combo_index INTEGER,
                    updated_at TEXT
                );
                CREATE TABLE IF NOT EXISTS feedback (
                    feedback_id TEXT PRIMARY KEY, tenant_id TEXT, reel_id TEXT,
                    text TEXT, category TEXT, severity TEXT, status TEXT,
                    action_taken TEXT, created_at TEXT, processed_at TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_feedback_tenant ON feedback(tenant_id);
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

    # --- publish ledger (cadence / duplicate safety) ---------------------- #
    def record_post(self, *, tenant_id: str, channel_id: str, platform: str,
                    reel_sha256: str, external_id: str | None = None) -> str:
        from reelforge.core.ids import new_id

        pid = new_id("post")
        with _LOCK, self._conn:
            self._conn.execute(
                "INSERT INTO posts VALUES (?,?,?,?,?,?,?)",
                (pid, tenant_id, channel_id, platform, reel_sha256, external_id,
                 datetime.now(timezone.utc).isoformat()),
            )
        return pid

    def count_posts_today(self, tenant_id: str, platform: str) -> int:
        start = datetime.now(timezone.utc).replace(
            hour=0, minute=0, second=0, microsecond=0).isoformat()
        row = self._conn.execute(
            "SELECT COUNT(*) c FROM posts WHERE tenant_id=? AND platform=? AND posted_at>=?",
            (tenant_id, platform, start),
        ).fetchone()
        return int(row["c"] if row else 0)

    def last_post_at(self, tenant_id: str, platform: str) -> str | None:
        row = self._conn.execute(
            "SELECT posted_at FROM posts WHERE tenant_id=? AND platform=? "
            "ORDER BY posted_at DESC LIMIT 1",
            (tenant_id, platform),
        ).fetchone()
        return row["posted_at"] if row else None

    def has_duplicate(self, tenant_id: str, platform: str, reel_sha256: str, since_iso: str) -> bool:
        row = self._conn.execute(
            "SELECT 1 FROM posts WHERE tenant_id=? AND platform=? AND reel_sha256=? "
            "AND posted_at>=? LIMIT 1",
            (tenant_id, platform, reel_sha256, since_iso),
        ).fetchone()
        return row is not None

    # --- channel profiles (retention learning) ---------------------------- #
    def get_profile(self, channel_id: str) -> ChannelProfile | None:
        row = self._conn.execute(
            "SELECT * FROM channel_profiles WHERE channel_id=?", (channel_id,)
        ).fetchone()
        if not row:
            return None
        p = ChannelProfile.model_validate_json(row["profile"])
        p.channel_id = channel_id
        p.version = int(row["version"])
        return p

    def upsert_profile(self, profile: ChannelProfile) -> None:
        with _LOCK, self._conn:
            self._conn.execute(
                "INSERT OR REPLACE INTO channel_profiles VALUES (?,?,?,?,?)",
                (profile.channel_id, profile.tenant_id if hasattr(profile, "tenant_id") else "self",
                 profile.version, profile.model_dump_json(),
                 (profile.updated_at.isoformat() if profile.updated_at else datetime.now(timezone.utc).isoformat())),
            )

    # --- posted trends (automation trend-dedup / variety) ----------------- #
    def record_posted_trend(self, *, tenant_id: str, trend_key: str, pipeline: str,
                            combo: str, job_id: str) -> None:
        with _LOCK, self._conn:
            self._conn.execute(
                "INSERT OR REPLACE INTO posted_trends VALUES (?,?,?,?,?,?)",
                (tenant_id, trend_key, pipeline, combo, job_id,
                 datetime.now(timezone.utc).isoformat()),
            )

    def is_trend_posted(self, tenant_id: str, trend_key: str, since_iso: str | None = None) -> bool:
        if since_iso is None:
            row = self._conn.execute(
                "SELECT 1 FROM posted_trends WHERE tenant_id=? AND trend_key=? LIMIT 1",
                (tenant_id, trend_key),
            ).fetchone()
        else:
            row = self._conn.execute(
                "SELECT 1 FROM posted_trends WHERE tenant_id=? AND trend_key=? AND posted_at>=? LIMIT 1",
                (tenant_id, trend_key, since_iso),
            ).fetchone()
        return row is not None

    def posted_today(self, tenant_id: str) -> int:
        """Distinct trends posted in the last 24h (variety / soft-dedup signal)."""
        since = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
        row = self._conn.execute(
            "SELECT COUNT(*) c FROM posted_trends WHERE tenant_id=? AND posted_at>=?",
            (tenant_id, since),
        ).fetchone()
        return int(row["c"] if row else 0)

    # --- automation state (ramp / pause / pipeline rotation) -------------- #
    def get_automation_state(self, tenant_id: str) -> dict:
        row = self._conn.execute(
            "SELECT * FROM automation_state WHERE tenant_id=?", (tenant_id,)
        ).fetchone()
        if not row:
            return {}
        return {k: row[k] for k in row.keys()}

    def upsert_automation_state(self, tenant_id: str, **fields) -> None:
        fields["tenant_id"] = tenant_id
        fields.setdefault("updated_at", datetime.now(timezone.utc).isoformat())
        cols = list(fields.keys())
        placeholders = ",".join("?" for _ in cols)
        with _LOCK, self._conn:
            self._conn.execute(
                f"INSERT OR REPLACE INTO automation_state ({','.join(cols)}) VALUES ({placeholders})",
                tuple(fields[c] for c in cols),
            )

    # --- qualitative feedback (quality complaints / praise from the operator) ---------- #
    def add_feedback(self, *, tenant_id: str, text: str, category: str = "uncategorized",
                     severity: str = "medium", reel_id: str = "") -> str:
        from reelforge.core.ids import new_id

        fid = new_id("fb")
        with _LOCK, self._conn:
            self._conn.execute(
                "INSERT INTO feedback VALUES (?,?,?,?,?,?,?,?,?,?)",
                (fid, tenant_id, reel_id, text, category, severity, "open", "",
                 datetime.now(timezone.utc).isoformat(), None),
            )
        return fid

    def list_feedback(self, tenant_id: str, status: str | None = None) -> list[dict]:
        if status:
            rows = self._conn.execute(
                "SELECT * FROM feedback WHERE tenant_id=? AND status=? ORDER BY created_at DESC",
                (tenant_id, status),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM feedback WHERE tenant_id=? ORDER BY created_at DESC", (tenant_id,),
            ).fetchall()
        return [{k: r[k] for k in r.keys()} for r in rows]

    def update_feedback(self, feedback_id: str, *, status: str, action_taken: str) -> None:
        with _LOCK, self._conn:
            self._conn.execute(
                "UPDATE feedback SET status=?, action_taken=?, processed_at=? WHERE feedback_id=?",
                (status, action_taken, datetime.now(timezone.utc).isoformat(), feedback_id),
            )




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
