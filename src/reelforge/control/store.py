"""SQLite Job store. Persists the full Job as JSON per row (Phase 0 simplicity).

Phase 7 splits this into normalized Postgres tables; the Orchestrator only talks
to this interface (get/upsert/list), so the swap is mechanical.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path

from reelforge.control.job import Job

_LOCK = threading.Lock()


class JobStore:
    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with _LOCK, self._conn:
            self._conn.execute(
                """CREATE TABLE IF NOT EXISTS jobs (
                    job_id TEXT PRIMARY KEY, tenant_id TEXT, state TEXT,
                    idempotency_key TEXT, payload TEXT, updated_at TEXT
                )"""
            )
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_jobs_idem ON jobs(tenant_id, idempotency_key)"
            )
            self._conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_tenant ON jobs(tenant_id)")

    def upsert(self, job: Job) -> None:
        job.touch()
        with _LOCK, self._conn:
            self._conn.execute(
                "INSERT OR REPLACE INTO jobs VALUES (?,?,?,?,?,?)",
                (job.job_id, job.tenant_id, job.state.value, job.idempotency_key,
                 job.model_dump_json(), job.updated_at.isoformat()),
            )

    def get(self, job_id: str) -> Job | None:
        row = self._conn.execute("SELECT payload FROM jobs WHERE job_id=?", (job_id,)).fetchone()
        return Job.model_validate_json(row["payload"]) if row else None

    def find_by_idempotency(self, tenant_id: str, key: str) -> Job | None:
        row = self._conn.execute(
            "SELECT payload FROM jobs WHERE tenant_id=? AND idempotency_key=?",
            (tenant_id, key),
        ).fetchone()
        return Job.model_validate_json(row["payload"]) if row else None

    def list(self, tenant_id: str, limit: int = 50) -> list[Job]:
        rows = self._conn.execute(
            "SELECT payload FROM jobs WHERE tenant_id=? ORDER BY updated_at DESC LIMIT ?",
            (tenant_id, limit),
        ).fetchall()
        return [Job.model_validate_json(r["payload"]) for r in rows]

    def close(self) -> None:
        self._conn.close()


_DEFAULT: JobStore | None = None


def get_job_store(db_path: Path | str | None = None) -> JobStore:
    global _DEFAULT
    if _DEFAULT is not None and db_path is None:
        return _DEFAULT
    if db_path is None:
        from reelforge.core.config import load_config

        db_path = load_config().paths.db_path
    _DEFAULT = JobStore(db_path)
    return _DEFAULT


def reset_job_store() -> None:
    global _DEFAULT
    _DEFAULT = None
