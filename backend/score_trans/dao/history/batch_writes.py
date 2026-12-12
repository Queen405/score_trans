"""批次写入前核对页面版本。重新排版只更新版面和附件，不改正文。"""

from __future__ import annotations

import json
import sqlite3

from ...models.common.errors import HistoryWriteConflict
from ...models.history.entities import (
    HistoryBatch,
    HistoryPage,
    HistoryRenderPageOcrText,
)
from ...models.history.schemas import BatchSaveExpectation
from ...models.render.layout import PUBLICATION_ENGINE_VERSION, A4LayoutRequest
from . import snapshots
from .codecs import (
    dump_render_layout_override,
    dump_render_page_ocr_texts,
    dump_string_list,
)
from .queries import get_batch, load_batch_rows
from .writes import (
    keep_transcription_edits,
    page_save_version,
)


def check_save_pages(
    conn: sqlite3.Connection,
    batch_id: int,
    batch_row: sqlite3.Row,
    pages: list[HistoryPage],
    expected: BatchSaveExpectation | None,
    pending_jianpu_page_ids: list[int] | None,
) -> list[sqlite3.Row]:
    """读取当前版本并检查本次请求确实覆盖整批。版本比对与后续写入共用写锁。"""
    current_pages = conn.execute(
        """SELECT id AS page_id, task_id, text_hash, jianpu_text,
                  musicxml_file_id, status, source_rotation,
                  CASE WHEN ? THEN working_musicxml END AS working_musicxml
           FROM history_page WHERE batch_id = ? ORDER BY position, id""",
        (expected is not None, batch_id),
    ).fetchall()
    expected_ids = {row["page_id"] for row in current_pages}
    if expected is not None and (
        expected.jianpu_text != batch_row["jianpu_text"]
        or set(expected.pending_jianpu_page_ids)
        != expected_ids.intersection(json.loads(batch_row["pending_jianpu_page_ids"]))
        or [page.model_dump() for page in expected.pages]
        != [page_save_version(row) for row in current_pages]
    ):
        raise HistoryWriteConflict("识别批次已更新，无法应用过期的转换结果")
    provided_ids = [page.id for page in pages]
    if len(provided_ids) != len(set(provided_ids)):
        raise ValueError("Batch save pages contain duplicate page ids")
    if set(provided_ids) != expected_ids:
        raise ValueError(
            "Batch save pages must include exactly the pages belonging to the batch"
        )
    if pending_jianpu_page_ids is not None and (
        len(set(pending_jianpu_page_ids)) != len(pending_jianpu_page_ids)
        or not expected_ids.issuperset(pending_jianpu_page_ids)
    ):
        raise ValueError("待合并页面必须属于当前批次，且不能重复")
    return current_pages


def update_batch_jianpu_text(
    conn: sqlite3.Connection, batch_id: int, jianpu_text: str, *, source: str
) -> HistoryBatch | None:
    row = conn.execute(
        "SELECT * FROM history_batch WHERE id = ?", (batch_id,)
    ).fetchone()
    if not row:
        return None
    if row["manual_jianpu_id"]:
        raise ValueError("请使用批次保存接口同步更新手写简谱及其 MusicXML")
    pending = None
    if source == "save" and jianpu_text != row["jianpu_text"]:
        pages = conn.execute(
            """SELECT id AS page_id, status FROM history_page
               WHERE batch_id = ? ORDER BY position, id""",
            (batch_id,),
        ).fetchall()
        pending = keep_transcription_edits(row, jianpu_text, pages, None)
    conn.execute(
        """UPDATE history_batch SET jianpu_text = ?, render_output_stale = 1,
               pending_jianpu_page_ids = COALESCE(?, pending_jianpu_page_ids)
           WHERE id = ?""",
        (
            jianpu_text,
            json.dumps(pending) if pending is not None else None,
            batch_id,
        ),
    )
    if source != "auto":
        snapshots.push_snapshot_locked(conn, batch_id, jianpu_text, source)
    return get_batch(conn, batch_id)


def update_batch_render_state(
    conn: sqlite3.Connection,
    batch_id: int,
    render_page_file_ids: list[str],
    render_page_ocr_texts: list[HistoryRenderPageOcrText],
    *,
    render_output_stale: bool,
    render_layout_key: str,
    render_layout_override: A4LayoutRequest | None = None,
    load_batch: bool = True,
    expected_render_state_revision: str | None = None,
) -> HistoryBatch | None:
    row = conn.execute(
        "SELECT * FROM history_batch WHERE id = ?", (batch_id,)
    ).fetchone()
    if not row:
        return None
    if expected_render_state_revision is not None:
        current = load_batch_rows(conn, row, include_musicxml=False)
        if current.render_state_revision() != expected_render_state_revision:
            raise HistoryWriteConflict("批次已更新，无法保存过期的排版结果")
    conn.execute(
        """
        UPDATE history_batch
        SET render_page_file_ids = ?, render_page_ocr_texts = ?,
            render_output_stale = ?, engine_version = ?, render_layout_key = ?,
            render_layout_override = ?
        WHERE id = ?
        """,
        (
            dump_string_list(render_page_file_ids),
            dump_render_page_ocr_texts(render_page_ocr_texts),
            int(render_output_stale),
            PUBLICATION_ENGINE_VERSION if render_page_file_ids else "",
            render_layout_key if render_page_file_ids else "",
            dump_render_layout_override(render_layout_override),
            batch_id,
        ),
    )
    if not load_batch:
        return HistoryBatch(
            id=batch_id,
            render_page_file_ids=list(render_page_file_ids),
            engine_version=(PUBLICATION_ENGINE_VERSION if render_page_file_ids else ""),
            render_layout_key=render_layout_key if render_page_file_ids else "",
            render_layout_override=render_layout_override,
            render_page_ocr_texts=list(render_page_ocr_texts),
            render_output_stale=render_output_stale,
        )
    row = conn.execute(
        "SELECT * FROM history_batch WHERE id = ?", (batch_id,)
    ).fetchone()
    return load_batch_rows(conn, row)
