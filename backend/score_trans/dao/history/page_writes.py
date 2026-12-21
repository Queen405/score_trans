"""源页的新增、旋转、识别状态与原谱恢复。批次拥有事务，页面操作不得提前提交。"""

from __future__ import annotations

import sqlite3

from ...models.history.entities import HistoryPage
from ...models.history.schemas import PageUpdate
from .codecs import (
    _dump_issues,
    dump_string_dict,
    dump_string_list,
    dump_text_anchors,
    dump_text_attachments,
)
from .queries import get_page
from .rows import row_to_page
from .writes import (
    page_updates,
    refresh_batch_status,
)


def insert_pages(
    conn: sqlite3.Connection, batch_id: int, pages: list[HistoryPage]
) -> None:
    for index, page in enumerate(pages):
        conn.execute(
            """
            INSERT INTO history_page
                (batch_id, input_file_name, input_file_id,
                 source_document_file_id, source_document_name, source_page_index,
                 source_rotation, task_id, musicxml_file_id,
                 jianpu_text, ocr_text, svg_file_id, engine_version,
                 document_revision, overlay_svg_file_id,
                 text_attachments, overlay_file_id, source_map_file_id, text_hash,
                 text_anchors, text_anchor_baseline_text,
                 text_anchor_baseline_anchors, status, issues_json,
                 completed_at, position, omr_file_id, original_musicxml, working_musicxml,
                 deleted_source_ids, recognition_candidate_selections)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                batch_id,
                page.input_file_name,
                page.input_file_id,
                page.source_document_file_id,
                page.source_document_name,
                page.source_page_index,
                page.source_rotation,
                page.task_id,
                page.musicxml_file_id,
                page.jianpu_text,
                page.ocr_text,
                page.svg_file_id,
                page.engine_version if page.svg_file_id else "",
                page.document_revision,
                page.overlay_svg_file_id,
                dump_text_attachments(page.text_attachments),
                page.overlay_file_id,
                page.source_map_file_id,
                page.text_hash,
                dump_text_anchors(page.text_anchors),
                page.text_anchor_baseline_text,
                dump_text_anchors(page.text_anchor_baseline_anchors),
                page.status,
                _dump_issues(page.error_message),
                page.completed_at,
                index,
                page.omr_file_id,
                page.original_musicxml,
                page.working_musicxml,
                dump_string_list(page.deleted_source_ids),
                dump_string_dict(page.recognition_candidate_selections),
            ),
        )


def restore_page_musicxml(
    conn: sqlite3.Connection, page_id: int, file_id: str, original: str
) -> HistoryPage | None:
    conn.execute(
        """
        UPDATE history_page
        SET original_musicxml = ?,
            working_musicxml = CASE
                WHEN working_musicxml = ''
                 AND deleted_source_ids IN ('', '[]')
                 AND recognition_candidate_selections IN ('', '{}')
                THEN ?
                ELSE working_musicxml
            END
        WHERE id = ? AND musicxml_file_id = ? AND original_musicxml = ''
        """,
        (original, original, page_id, file_id),
    )
    row = conn.execute("SELECT * FROM history_page WHERE id = ?", (page_id,)).fetchone()
    return row_to_page(row) if row else None


def update_page(
    conn: sqlite3.Connection, page_id: int, patch: PageUpdate
) -> HistoryPage | None:
    # 列名只取自固定的 DTO 定义。None 表示保留，空文本、空数组和 0 都要写入。
    columns = page_updates(patch)
    updates = [f"{name} = ?" for name in columns]
    values = list(columns.values())
    exists = conn.execute(
        "SELECT id, batch_id, completed_at FROM history_page WHERE id = ?",
        (page_id,),
    ).fetchone()
    if not exists:
        return None
    if patch.status in ("completed", "failed") and not exists["completed_at"]:
        updates.append("completed_at = datetime('now', 'localtime')")
    if updates:
        values.append(page_id)
        conn.execute(
            f"UPDATE history_page SET {', '.join(updates)} WHERE id = ?",
            values,
        )
        refresh_batch_status(conn, exists["batch_id"])
    return get_page(conn, page_id)
