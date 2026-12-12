from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Any

from ...models.common.messages import LocalizedMessage, original, technical
from ...models.common.paths import LEGACY_WORK_DIR, USER_WORK_DIR
from ...models.tasks.entities import TaskProgress, TaskStatus
from ...models.tasks.schemas import TaskStatusEvent
from ..storage import migrate_legacy_sqlite

DEFAULT_DB_PATH = USER_WORK_DIR / "tasks.db"
LEGACY_DB_PATH = LEGACY_WORK_DIR / "tasks.db"


class TaskDao:
    """SQLite persistence for background task state."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path = Path(db_path) if db_path else DEFAULT_DB_PATH
        if db_path is None:
            migrate_legacy_sqlite(self.db_path, LEGACY_DB_PATH)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS task_state (
                    task_id TEXT PRIMARY KEY,
                    status TEXT NOT NULL DEFAULT 'pending',
                    stage TEXT NOT NULL DEFAULT '',
                    percent INTEGER NOT NULL DEFAULT 0,
                    message TEXT NOT NULL DEFAULT '',
                    result TEXT,
                    error TEXT,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    expires_at REAL
                )
                """
            )
            columns = {
                row["name"] for row in conn.execute("PRAGMA table_info(task_state)")
            }
            for column in ("message_json", "error_json"):
                if column not in columns:
                    conn.execute(f"ALTER TABLE task_state ADD COLUMN {column} TEXT")
            conn.commit()

    def save(self, progress: TaskProgress) -> None:
        result_json = (
            json.dumps(progress.result, ensure_ascii=False)
            if progress.result is not None
            else None
        )
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO task_state (task_id, status, stage, percent, message_json, result, error_json,
                                        created_at, updated_at, expires_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(task_id) DO UPDATE SET
                    status=excluded.status, stage=excluded.stage, percent=excluded.percent,
                    message_json=excluded.message_json, result=excluded.result, error_json=excluded.error_json,
                    updated_at=excluded.updated_at, expires_at=excluded.expires_at
                """,
                (
                    progress.task_id,
                    progress.status.value,
                    progress.stage,
                    progress.percent,
                    progress.message.model_dump_json(exclude_none=True)
                    if progress.message
                    else "null",
                    result_json,
                    progress.error.model_dump_json(exclude_none=True)
                    if progress.error
                    else "null",
                    progress.created_at,
                    progress.updated_at,
                    progress.expires_at,
                ),
            )
            conn.commit()

    def load(self, task_id: str) -> TaskProgress | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM task_state WHERE task_id = ?", (task_id,)
            ).fetchone()
            if not row:
                return None
            return self._row_to_progress(row)

    def load_statuses(self, task_ids: list[str], now: float) -> list[TaskStatusEvent]:
        if not task_ids:
            return []
        placeholders = ",".join("?" for _ in task_ids)
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT task_id, status, stage, percent, message, error, message_json, error_json, updated_at "
                f"FROM task_state WHERE task_id IN ({placeholders}) "
                "AND (expires_at IS NULL OR expires_at > ?)",
                (*task_ids, now),
            ).fetchall()
        statuses = []
        for row in rows:
            values = dict(row)
            for name in ("message", "error"):
                values[name] = _read_message(row, name)
            if values["status"] not in {s.value for s in TaskStatus}:
                values["status"] = TaskStatus.FAILED.value
                values["error"] = technical("issue.recovery", row["status"])
            statuses.append(TaskStatusEvent(**values))
        return statuses

    def load_active(self, now: float | None = None) -> list[TaskProgress]:
        """Load non-expired tasks for recovery on startup."""
        now = time.time() if now is None else now
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT *
                FROM task_state
                WHERE status IN (?, ?)
                  AND (expires_at IS NULL OR expires_at > ?)
                """,
                (TaskStatus.PENDING.value, TaskStatus.RUNNING.value, now),
            ).fetchall()
            return [self._row_to_progress(r) for r in rows]

    def delete(self, task_id: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM task_state WHERE task_id = ?", (task_id,))
            conn.commit()

    def delete_expired(self, now: float | None = None) -> int:
        now = time.time() if now is None else now
        with self._connect() as conn:
            cursor = conn.execute(
                "DELETE FROM task_state WHERE expires_at IS NOT NULL AND expires_at <= ?",
                (now,),
            )
            conn.commit()
            return cursor.rowcount

    @staticmethod
    def _row_to_progress(row: sqlite3.Row) -> TaskProgress:
        result_raw = row["result"]
        result: dict[str, Any] | None = json.loads(result_raw) if result_raw else None
        if row["message_json"] is None and isinstance(result, dict):
            # An unexpired task may predate structured warnings. Do not modify its stored result.
            for item in [result, *(result.get("pages") or [])]:
                if not isinstance(item, dict):
                    continue
                for name in ("warnings", "validation_errors"):
                    if isinstance(item.get(name), list):
                        item[name] = [
                            original(value).model_dump()
                            if isinstance(value, str)
                            else value
                            for value in item[name]
                        ]
        raw_status = str(row["status"])
        try:
            status = TaskStatus(raw_status)
            error = _read_message(row, "error")
        except ValueError:
            status = TaskStatus.FAILED
            diagnostic = f"Unknown persisted task status: {raw_status!r}"
            error = technical("issue.recovery", diagnostic)
        return TaskProgress(
            task_id=row["task_id"],
            status=status,
            stage=row["stage"],
            percent=row["percent"],
            message=_read_message(row, "message"),
            result=result,
            error=error,
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            expires_at=row["expires_at"],
        )


def _read_message(row: sqlite3.Row, name: str) -> LocalizedMessage | None:
    raw = row[name + "_json"]
    if raw is None:
        return original(row[name]) if row[name] else None
    if raw == "null":
        return None
    try:
        return LocalizedMessage.model_validate_json(raw)
    except ValueError:
        return technical("issue.recovery", "Invalid task message")
