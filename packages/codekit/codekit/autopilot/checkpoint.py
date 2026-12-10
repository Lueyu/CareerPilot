"""Local device.sqlite WAL checkpoint store for crash-recoverable codekit.autopilot runs."""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from typing import Any
import uuid


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def default_device_db_path(home: Path | None = None) -> Path:
    root = home if home is not None else (Path.home() / ".interviewbuddy")
    return root / "device.sqlite"


class AutopilotCheckpointStore:
    """Transactional SQLite WAL store holding local analysis runs and step checkpoints."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path = Path(db_path) if db_path is not None else default_device_db_path()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS autopilot_runs (
                    run_id TEXT PRIMARY KEY,
                    repo_key TEXT NOT NULL,
                    target_sha TEXT NOT NULL,
                    status TEXT NOT NULL,
                    context_json TEXT NOT NULL,
                    error_category TEXT,
                    error_message TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_autopilot_runs_repo_key
                    ON autopilot_runs(repo_key, updated_at);

                CREATE TABLE IF NOT EXISTS autopilot_steps (
                    run_id TEXT NOT NULL,
                    step_key TEXT NOT NULL,
                    stage TEXT NOT NULL,
                    status TEXT NOT NULL,
                    requires_json TEXT NOT NULL DEFAULT '[]',
                    payload_json TEXT NOT NULL DEFAULT '{}',
                    artifact_json TEXT,
                    usage_json TEXT,
                    request_meta_json TEXT,
                    error_category TEXT,
                    error_message TEXT,
                    attempt_count INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (run_id, step_key),
                    FOREIGN KEY (run_id) REFERENCES autopilot_runs(run_id) ON DELETE CASCADE
                );
                """
            )

    def start_run(
        self,
        *,
        repo_key: str,
        target_sha: str,
        context: dict[str, Any],
        run_id: str | None = None,
    ) -> str:
        rid = run_id or uuid.uuid4().hex
        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO autopilot_runs (
                    run_id, repo_key, target_sha, status, context_json, created_at, updated_at
                ) VALUES (?, ?, ?, 'RUNNING', ?, ?, ?)
                ON CONFLICT(run_id) DO UPDATE SET
                    repo_key = excluded.repo_key,
                    target_sha = excluded.target_sha,
                    status = 'RUNNING',
                    context_json = excluded.context_json,
                    updated_at = excluded.updated_at
                """,
                (rid, repo_key, target_sha, json.dumps(context, ensure_ascii=False), now, now),
            )
        return rid

    def load_run(self, run_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM autopilot_runs WHERE run_id = ?", (run_id,)).fetchone()
        if row is None:
            return None
        return {
            "run_id": str(row["run_id"]),
            "repo_key": str(row["repo_key"]),
            "target_sha": str(row["target_sha"]),
            "status": str(row["status"]),
            "context": json.loads(str(row["context_json"])),
            "error_category": row["error_category"],
            "error_message": row["error_message"],
            "created_at": str(row["created_at"]),
            "updated_at": str(row["updated_at"]),
        }

    def save_step(
        self,
        *,
        run_id: str,
        step_key: str,
        stage: str,
        status: str,
        requires: list[str] | None = None,
        payload: dict[str, Any] | None = None,
        artifact: dict[str, Any] | None = None,
        usage: dict[str, Any] | None = None,
        request_meta: dict[str, Any] | None = None,
        error_category: str | None = None,
        error_message: str | None = None,
    ) -> None:
        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO autopilot_steps (
                    run_id, step_key, stage, status, requires_json, payload_json,
                    artifact_json, usage_json, request_meta_json,
                    error_category, error_message, attempt_count, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
                ON CONFLICT(run_id, step_key) DO UPDATE SET
                    stage = excluded.stage,
                    status = excluded.status,
                    requires_json = excluded.requires_json,
                    payload_json = excluded.payload_json,
                    artifact_json = COALESCE(excluded.artifact_json, autopilot_steps.artifact_json),
                    usage_json = COALESCE(excluded.usage_json, autopilot_steps.usage_json),
                    request_meta_json = COALESCE(excluded.request_meta_json, autopilot_steps.request_meta_json),
                    error_category = excluded.error_category,
                    error_message = excluded.error_message,
                    attempt_count = autopilot_steps.attempt_count + 1,
                    updated_at = excluded.updated_at
                """,
                (
                    run_id,
                    step_key,
                    stage,
                    status,
                    json.dumps(requires or [], ensure_ascii=False),
                    json.dumps(payload or {}, ensure_ascii=False),
                    json.dumps(artifact, ensure_ascii=False) if artifact is not None else None,
                    json.dumps(usage, ensure_ascii=False) if usage is not None else None,
                    json.dumps(request_meta, ensure_ascii=False) if request_meta is not None else None,
                    error_category,
                    error_message,
                    now,
                ),
            )
            conn.execute("UPDATE autopilot_runs SET updated_at = ? WHERE run_id = ?", (now, run_id))

    def load_artifacts(self, run_id: str) -> dict[str, dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT step_key, artifact_json
                FROM autopilot_steps
                WHERE run_id = ? AND status = 'SUCCEEDED' AND artifact_json IS NOT NULL
                ORDER BY step_key
                """,
                (run_id,),
            ).fetchall()
        return {str(row["step_key"]): json.loads(str(row["artifact_json"])) for row in rows}

    def complete_run(
        self,
        run_id: str,
        *,
        status: str = "SUCCEEDED",
        error_category: str | None = None,
        error_message: str | None = None,
    ) -> None:
        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE autopilot_runs
                SET status = ?, error_category = ?, error_message = ?, updated_at = ?
                WHERE run_id = ?
                """,
                (status, error_category, error_message, now, run_id),
            )

    def delete_repo_checkpoints(self, repo_key: str) -> int:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM autopilot_runs WHERE repo_key = ?", (repo_key,))
            return int(cur.rowcount or 0)
