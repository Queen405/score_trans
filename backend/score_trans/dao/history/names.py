"""批次重命名与新建共用大小写无关的名称空间。占用检查和实际写入必须使用同一写事务。"""

from __future__ import annotations

import re
import sqlite3

_DEFAULT_BATCH_NAME = "未命名批次"

BATCH_NAME_CANDIDATES = """
    SELECT b.id, b.display_name, (
        SELECT p.input_file_name FROM history_page p WHERE p.batch_id = b.id
        ORDER BY p.position, p.id LIMIT 1
    ) AS first_file_name
    FROM history_batch b
"""


def _available_batch_name(requested: str, occupied: set[str]) -> str:
    if requested.casefold() not in occupied:
        return requested
    base = re.sub(r" \([0-9]+\)$", "", requested) or requested
    number = 2
    while f"{base} ({number})".casefold() in occupied:
        number += 1
    return f"{base} ({number})"


def allocate_batch_display_name(
    conn: sqlite3.Connection,
    requested: str | None,
    *,
    exclude_id: int | None = None,
) -> str:
    rows = conn.execute(
        "SELECT display_name FROM history_batch WHERE display_name IS NOT NULL AND id IS NOT ?",
        (exclude_id,),
    )
    taken = {row["display_name"].casefold() for row in rows}
    name = (requested or "").strip() or _DEFAULT_BATCH_NAME
    return _available_batch_name(name, taken)


def set_batch_display_name(
    conn: sqlite3.Connection, batch_id: int, name: str | None
) -> str | None:
    row = conn.execute(
        BATCH_NAME_CANDIDATES + " WHERE b.id = ?", (batch_id,)
    ).fetchone()
    if row is None:
        return None
    allocated = allocate_batch_display_name(
        conn,
        (name or "").strip() or row["first_file_name"],
        exclude_id=batch_id,
    )
    conn.execute(
        "UPDATE history_batch SET display_name = ? WHERE id = ?",
        (allocated, batch_id),
    )
    return allocated


def set_page_display_name(
    conn: sqlite3.Connection, page_id: int, name: str | None
) -> bool:
    cursor = conn.execute(
        "UPDATE history_page SET display_name = ? WHERE id = ?",
        (name, page_id),
    )
    return cursor.rowcount == 1
