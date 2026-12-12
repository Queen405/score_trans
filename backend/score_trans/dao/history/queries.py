"""在调用方提供的同一读事务内获取批次及页面。列表与缓存扫描只查询所需列。"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from ...models.common.types import IMAGE_SUFFIXES
from ...models.history.entities import (
    HistoryBatch,
    HistoryBatchSummary,
    HistoryPage,
    HistorySourceType,
)
from .codecs import (
    load_string_list,
)
from .rows import row_to_batch_rows, row_to_page


def _history_source_type(filename: str) -> HistorySourceType | None:
    suffix = Path(filename).suffix.lower()
    if suffix in IMAGE_SUFFIXES:
        return "image"
    if suffix in {".musicxml", ".xml", ".mxl"}:
        return "xml"
    if suffix == ".pdf":
        return "pdf"
    if suffix == ".txt":
        return "jianpu"
    return None


_PAGE_FILE_ID_COLUMNS = (
    "input_file_id",
    "source_document_file_id",
    "musicxml_file_id",
    "svg_file_id",
    "overlay_svg_file_id",
    "overlay_file_id",
    "source_map_file_id",
    "omr_file_id",
)


def load_batch_rows(
    conn: sqlite3.Connection,
    row: sqlite3.Row,
    *,
    include_musicxml: bool = True,
) -> HistoryBatch:
    columns = [
        column_row["name"]
        for column_row in conn.execute("PRAGMA table_info(history_page)")
        if include_musicxml
        or column_row["name"] not in {"original_musicxml", "working_musicxml"}
    ]
    page_rows = conn.execute(
        f"SELECT {', '.join(columns)} FROM history_page "
        "WHERE batch_id = ? ORDER BY position ASC, id ASC",
        (row["id"],),
    ).fetchall()
    return row_to_batch_rows(row, page_rows)


def count_batches(conn: sqlite3.Connection) -> int:
    return int(conn.execute("SELECT COUNT(*) FROM history_batch").fetchone()[0])


def list_batch_summaries(
    conn: sqlite3.Connection, *, limit: int | None = None, before_id: int | None = None
) -> list[HistoryBatchSummary]:
    cursor_filter = "WHERE b.id < ?" if before_id is not None else ""
    params = (() if before_id is None else (before_id,)) + (
        -1 if limit is None else limit,
    )
    summaries: dict[int, HistoryBatchSummary] = {}
    rows = conn.execute(
        f"""
        WITH batch_slice AS (
            SELECT b.id, b.created_at, b.page_count, b.status,
                   b.manual_jianpu_id, b.display_name
            FROM history_batch b
            {cursor_filter}
            ORDER BY b.id DESC
            LIMIT ?
        )
        SELECT b.*, p.input_file_name, p.source_document_name,
               p.completed_at, p.musicxml_file_id
        FROM batch_slice b
        LEFT JOIN history_page p ON p.batch_id = b.id
        ORDER BY b.id DESC, p.position ASC, p.id ASC
        """,
        params,
    )
    for row in rows:
        batch_id = row["id"]
        filename = row["input_file_name"] or ""
        summary = summaries.get(batch_id)
        if summary is None:
            summary = summaries[batch_id] = HistoryBatchSummary(
                id=batch_id,
                created_at=row["created_at"],
                page_count=row["page_count"],
                status=row["status"],
                first_file_name=filename,
                display_name=row["display_name"],
            )
        completed_at = row["completed_at"] or ""
        summary.last_completed_at = max(summary.last_completed_at, completed_at)
        source_type = (
            ("xml" if row["musicxml_file_id"] else "jianpu")
            if row["manual_jianpu_id"]
            else _history_source_type(row["source_document_name"] or filename)
        )
        if source_type and source_type not in summary.source_types:
            summary.source_types.append(source_type)
    return list(summaries.values())


def list_batches(conn: sqlite3.Connection) -> list[HistoryBatch]:
    batch_rows = conn.execute("SELECT * FROM history_batch ORDER BY id DESC").fetchall()
    page_rows = conn.execute(
        """
        SELECT *
        FROM history_page
        ORDER BY batch_id DESC, position ASC, id ASC
        """
    ).fetchall()

    pages_by_batch: dict[int, list[sqlite3.Row]] = {}
    for page_row in page_rows:
        pages_by_batch.setdefault(int(page_row["batch_id"]), []).append(page_row)
    return [
        row_to_batch_rows(
            batch_row,
            pages_by_batch.get(int(batch_row["id"]), []),
        )
        for batch_row in batch_rows
    ]


def referenced_file_ids(conn: sqlite3.Connection) -> set[str]:
    """Return every upload file ID retained by history records."""
    referenced: set[str] = set()
    page_rows = conn.execute(
        f"SELECT {', '.join(_PAGE_FILE_ID_COLUMNS)} FROM history_page"
    ).fetchall()
    batch_rows = conn.execute(
        "SELECT render_page_file_ids FROM history_batch"
    ).fetchall()

    for row in page_rows:
        referenced.update(
            str(row[column]) for column in _PAGE_FILE_ID_COLUMNS if row[column]
        )
    for row in batch_rows:
        referenced.update(load_string_list(row["render_page_file_ids"]))
    return referenced


def get_batch(
    conn: sqlite3.Connection, batch_id: int, *, include_musicxml: bool = True
) -> HistoryBatch | None:
    row = conn.execute(
        "SELECT * FROM history_batch WHERE id = ?", (batch_id,)
    ).fetchone()
    if not row:
        return None
    return load_batch_rows(conn, row, include_musicxml=include_musicxml)


def get_page(conn: sqlite3.Connection, page_id: int) -> HistoryPage | None:
    row = conn.execute("SELECT * FROM history_page WHERE id = ?", (page_id,)).fetchone()
    if not row:
        return None
    return row_to_page(row)


def get_manual_jianpu_batch(
    conn: sqlite3.Connection, manual_jianpu_id: str
) -> HistoryBatch | None:
    row = conn.execute(
        "SELECT * FROM history_batch WHERE manual_jianpu_id = ?",
        (manual_jianpu_id,),
    ).fetchone()
    return load_batch_rows(conn, row) if row else None
