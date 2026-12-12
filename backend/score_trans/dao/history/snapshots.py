"""快照与对应正文同事务写入，连续相同内容去重。"""

from __future__ import annotations

import sqlite3

from ...models.history.entities import (
    JianpuSnapshot,
)

MAX_SNAPSHOTS = 3


def push_snapshot_locked(
    conn: sqlite3.Connection,
    batch_id: int,
    jianpu_text: str,
    source: str,
) -> None:
    latest = conn.execute(
        "SELECT jianpu_text FROM history_jianpu_snapshot "
        "WHERE batch_id = ? ORDER BY id DESC LIMIT 1",
        (batch_id,),
    ).fetchone()
    if latest and latest["jianpu_text"] == jianpu_text:
        return
    conn.execute(
        "INSERT INTO history_jianpu_snapshot "
        "(batch_id, jianpu_text, source) VALUES (?, ?, ?)",
        (batch_id, jianpu_text, source),
    )
    conn.execute(
        "DELETE FROM history_jianpu_snapshot WHERE batch_id = ? "
        "AND id NOT IN (SELECT id FROM history_jianpu_snapshot "
        "WHERE batch_id = ? ORDER BY id DESC LIMIT ?)",
        (batch_id, batch_id, MAX_SNAPSHOTS),
    )


def list_snapshots(conn: sqlite3.Connection, batch_id: int) -> list[JianpuSnapshot]:
    rows = conn.execute(
        "SELECT id, batch_id, jianpu_text, source, created_at "
        "FROM history_jianpu_snapshot WHERE batch_id = ? "
        "ORDER BY id DESC LIMIT ?",
        (batch_id, MAX_SNAPSHOTS),
    ).fetchall()
    return [_row_to_snapshot(r) for r in rows]


def _row_to_snapshot(row: sqlite3.Row) -> JianpuSnapshot:
    return JianpuSnapshot(
        id=row["id"],
        batch_id=row["batch_id"],
        jianpu_text=row["jianpu_text"],
        source=row["source"],
        created_at=row["created_at"],
    )
