"""在写锁内检查页面归属和运行状态，按新顺序更新正文并使旧版面失效。"""

from __future__ import annotations

import json
import re
import sqlite3

from ...models.history.entities import (
    HistoryBatch,
)
from .queries import load_batch_rows


def reorder_pages(
    conn: sqlite3.Connection,
    batch_id: int,
    jianpu_text: str,
    page_orders: list[tuple[int, str]],
) -> HistoryBatch | None:
    batch_row = conn.execute(
        "SELECT pending_jianpu_page_ids FROM history_batch WHERE id = ?",
        (batch_id,),
    ).fetchone()
    if not batch_row:
        return None
    pending_ids = set(json.loads(batch_row["pending_jianpu_page_ids"]))

    existing_pages = conn.execute(
        "SELECT id, status FROM history_page WHERE batch_id = ?",
        (batch_id,),
    ).fetchall()
    existing_ids = {row["id"] for row in existing_pages}
    requested_ids = [item[0] for item in page_orders]

    if len(requested_ids) != len(set(requested_ids)):
        raise ValueError("Duplicate page IDs in reorder request")
    if set(requested_ids) != existing_ids:
        raise ValueError("Page IDs do not match batch pages")

    active_statuses = {"pending", "processing"}
    active_pages = [
        row["id"] for row in existing_pages if row["status"] in active_statuses
    ]
    if active_pages:
        raise ValueError(
            f"Cannot reorder while pages have active tasks: {active_pages}"
        )

    marker_count = len(re.findall(r"//\s*@page\s+\d+", jianpu_text))
    if marker_count > 0 and marker_count != len(page_orders):
        raise ValueError(
            f"Batch jianpu_text has {marker_count} page markers "
            f"but {len(page_orders)} pages were provided"
        )

    for position, (page_id, page_jianpu_text) in enumerate(page_orders):
        conn.execute(
            """
            UPDATE history_page
            SET position = ?, jianpu_text = COALESCE(?, jianpu_text)
            WHERE id = ? AND batch_id = ?
            """,
            (
                position,
                None if page_id in pending_ids else page_jianpu_text,
                page_id,
                batch_id,
            ),
        )

    conn.execute(
        """
        UPDATE history_batch
        SET jianpu_text = ?,
            render_page_file_ids = '[]',
            render_page_ocr_texts = '[]',
            render_output_stale = 1
        WHERE id = ?
        """,
        (jianpu_text, batch_id),
    )

    row = conn.execute(
        "SELECT * FROM history_batch WHERE id = ?", (batch_id,)
    ).fetchone()
    return load_batch_rows(conn, row)
