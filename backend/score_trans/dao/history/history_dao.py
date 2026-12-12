from __future__ import annotations

import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Literal

from ...models.common.errors import HistoryWriteConflict
from ...models.common.paths import USER_WORK_DIR
from ...models.common.types import IMAGE_SUFFIXES
from ...models.history.entities import (
    HistoryBatch,
    HistoryBatchSummary,
    HistoryPage,
    HistoryRenderPageOcrText,
    HistorySourceType,
    JianpuSnapshot,
    working_musicxml_sha256,
)
from ...models.history.schemas import BatchSaveExpectation
from ...models.provenance.schemas import SourceTextAttachment, TextAnchor
from ...models.render.layout import PUBLICATION_ENGINE_VERSION, A4LayoutRequest
from ...utils.jianpu_pages import pages_with_jianpu_body
from .codecs import (
    dump_render_layout_override,
    dump_render_page_ocr_texts,
    dump_string_dict,
    dump_string_list,
    dump_text_anchors,
    dump_text_attachments,
    load_string_list,
)
from .rows import row_to_batch_rows, row_to_page
from .schema import initialize_schema

DEFAULT_DB_PATH = USER_WORK_DIR / "history.db"
_MAX_SNAPSHOTS = 3
_MIN_SQLITE_VERSION = (3, 35, 0)
_DEFAULT_BATCH_NAME = "未命名批次"
_BATCH_NAME_CANDIDATES = """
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


class HistoryDao:
    def __init__(self, db_path: str | Path | None = None) -> None:
        self._require_supported_sqlite()
        self.db_path = Path(db_path) if db_path else DEFAULT_DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as conn, conn:
            initialize_schema(conn)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA busy_timeout = 5000")
        return conn

    @staticmethod
    def _require_supported_sqlite() -> None:
        if sqlite3.sqlite_version_info >= _MIN_SQLITE_VERSION:
            return
        minimum = ".".join(str(part) for part in _MIN_SQLITE_VERSION)
        raise RuntimeError(
            "History database requires SQLite "
            f"{minimum} or newer (found {sqlite3.sqlite_version})"
        )

    def count_batches(self) -> int:
        with closing(self._connect()) as conn, conn:
            return int(conn.execute("SELECT COUNT(*) FROM history_batch").fetchone()[0])

    def list_batch_summaries(
        self, *, limit: int | None = None, before_id: int | None = None
    ) -> list[HistoryBatchSummary]:
        cursor_filter = "WHERE b.id < ?" if before_id is not None else ""
        params = (() if before_id is None else (before_id,)) + (
            -1 if limit is None else limit,
        )
        summaries: dict[int, HistoryBatchSummary] = {}
        with closing(self._connect()) as conn, conn:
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

    def list_batches(self) -> list[HistoryBatch]:
        with closing(self._connect()) as conn, conn:
            batch_rows = conn.execute(
                "SELECT * FROM history_batch ORDER BY id DESC"
            ).fetchall()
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

    def referenced_file_ids(self) -> set[str]:
        """Return every upload file ID retained by history records."""
        referenced: set[str] = set()
        with closing(self._connect()) as conn, conn:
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
        self, batch_id: int, *, include_musicxml: bool = True
    ) -> HistoryBatch | None:
        with closing(self._connect()) as conn, conn:
            row = conn.execute(
                "SELECT * FROM history_batch WHERE id = ?", (batch_id,)
            ).fetchone()
            if not row:
                return None
            return self._row_to_batch(conn, row, include_musicxml=include_musicxml)

    def get_page(self, page_id: int) -> HistoryPage | None:
        with closing(self._connect()) as conn, conn:
            row = conn.execute(
                "SELECT * FROM history_page WHERE id = ?", (page_id,)
            ).fetchone()
            if not row:
                return None
            return row_to_page(row)

    @staticmethod
    def _allocate_batch_display_name(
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

    def set_batch_display_name(self, batch_id: int, name: str | None) -> str | None:
        with closing(self._connect()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                _BATCH_NAME_CANDIDATES + " WHERE b.id = ?", (batch_id,)
            ).fetchone()
            if row is None:
                return None
            allocated = self._allocate_batch_display_name(
                conn,
                (name or "").strip() or row["first_file_name"],
                exclude_id=batch_id,
            )
            conn.execute(
                "UPDATE history_batch SET display_name = ? WHERE id = ?",
                (allocated, batch_id),
            )
            return allocated

    def set_page_display_name(self, page_id: int, name: str | None) -> bool:
        with closing(self._connect()) as conn, conn:
            cursor = conn.execute(
                "UPDATE history_page SET display_name = ? WHERE id = ?",
                (name, page_id),
            )
            return cursor.rowcount == 1

    def get_manual_jianpu_batch(self, manual_jianpu_id: str) -> HistoryBatch | None:
        with closing(self._connect()) as conn, conn:
            row = conn.execute(
                "SELECT * FROM history_batch WHERE manual_jianpu_id = ?",
                (manual_jianpu_id,),
            ).fetchone()
            return self._row_to_batch(conn, row) if row else None

    def restore_page_musicxml(
        self, page_id: int, file_id: str, original: str
    ) -> HistoryPage | None:
        with closing(self._connect()) as conn, conn:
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
            row = conn.execute(
                "SELECT * FROM history_page WHERE id = ?", (page_id,)
            ).fetchone()
            return row_to_page(row) if row else None

    def create_batch(
        self,
        pages: list[HistoryPage],
        render_page_file_ids: list[str] | None = None,
        jianpu_text: str = "",
        render_page_ocr_texts: list[HistoryRenderPageOcrText] | None = None,
        render_output_stale: bool = False,
        render_layout_key: str = "",
        render_layout_override: A4LayoutRequest | None = None,
        manual_jianpu_id: str | None = None,
    ) -> HistoryBatch:
        with closing(self._connect()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            display_name = self._allocate_batch_display_name(
                conn, pages[0].input_file_name if pages else None
            )
            cursor = conn.execute(
                """
                INSERT INTO history_batch
                    (display_name, page_count, jianpu_text, render_page_file_ids, render_page_ocr_texts,
                     render_output_stale, engine_version, document_revision,
                     render_layout_key, render_layout_override, manual_jianpu_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, '', ?, ?, ?)
                ON CONFLICT(manual_jianpu_id) DO NOTHING
                """,
                (
                    display_name,
                    len(pages),
                    jianpu_text,
                    dump_string_list(render_page_file_ids or []),
                    dump_render_page_ocr_texts(render_page_ocr_texts or []),
                    int(render_output_stale),
                    PUBLICATION_ENGINE_VERSION if render_page_file_ids else "",
                    render_layout_key if render_page_file_ids else "",
                    dump_render_layout_override(render_layout_override),
                    manual_jianpu_id,
                ),
            )
            if not cursor.rowcount:
                row = conn.execute(
                    "SELECT * FROM history_batch WHERE manual_jianpu_id = ?",
                    (manual_jianpu_id,),
                ).fetchone()
                return self._row_to_batch(conn, row)
            batch_id = cursor.lastrowid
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
                         text_anchor_baseline_anchors, status, error_message,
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
                        page.error_message,
                        page.completed_at,
                        index,
                        page.omr_file_id,
                        page.original_musicxml,
                        page.working_musicxml,
                        dump_string_list(page.deleted_source_ids),
                        dump_string_dict(page.recognition_candidate_selections),
                    ),
                )
            batch_status = _batch_status([p.status for p in pages])
            conn.execute(
                "UPDATE history_batch SET status = ? WHERE id = ?",
                (batch_status, batch_id),
            )
            if manual_jianpu_id is not None:
                self._push_snapshot_locked(conn, batch_id, jianpu_text, "save")
            conn.commit()
            row = conn.execute(
                "SELECT * FROM history_batch WHERE id = ?", (batch_id,)
            ).fetchone()
            return self._row_to_batch(conn, row)

    def update_batch_jianpu_text(
        self, batch_id: int, jianpu_text: str, *, source: str = "save"
    ) -> HistoryBatch | None:
        with closing(self._connect()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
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
                pending = _keep_transcription_edits(row, jianpu_text, pages, None)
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
            conn.commit()
            row = conn.execute(
                "SELECT * FROM history_batch WHERE id = ?", (batch_id,)
            ).fetchone()
            return self._row_to_batch(conn, row)

    def push_snapshot(
        self, batch_id: int, jianpu_text: str, source: str = "save"
    ) -> None:
        """Persist a jianpu_text snapshot for the batch after an overwrite.

        Deduplicates against the most recent snapshot and keeps only the newest
        three records per batch. Empty text is still recorded.
        """
        with closing(self._connect()) as conn, conn:
            if not conn.execute(
                "SELECT 1 FROM history_batch WHERE id = ?", (batch_id,)
            ).fetchone():
                return
            self._push_snapshot_locked(conn, batch_id, jianpu_text, source)
            conn.commit()

    @staticmethod
    def _push_snapshot_locked(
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
            (batch_id, batch_id, _MAX_SNAPSHOTS),
        )

    @staticmethod
    def _save_page_locked(
        conn: sqlite3.Connection, page: HistoryPage, *, replace_working_musicxml: bool
    ) -> None:
        conn.execute(
            """
            UPDATE history_page
            SET task_id = ?, musicxml_file_id = ?,
                notation_options = COALESCE(?, notation_options), jianpu_text = ?, ocr_text = ?,
                text_attachments = ?, svg_file_id = ?, overlay_file_id = ?,
                source_map_file_id = ?, text_hash = ?, text_anchors = ?,
                text_anchor_baseline_text = ?, text_anchor_baseline_anchors = ?, status = ?,
                completed_at = CASE WHEN status = 'processing' AND ? = 'completed'
                    THEN datetime('now', 'localtime') ELSE completed_at END,
                error_message = ?, omr_file_id = ?,
                original_musicxml = COALESCE(NULLIF(?, ''), original_musicxml),
                working_musicxml = COALESCE(?, working_musicxml),
                deleted_source_ids = ?, recognition_candidate_selections = ?
            WHERE id = ?
            """,
            (
                page.task_id,
                page.musicxml_file_id,
                page.notation_options.model_dump_json()
                if page.notation_options
                else None,
                page.jianpu_text,
                page.ocr_text,
                dump_text_attachments(page.text_attachments),
                page.svg_file_id,
                page.overlay_file_id,
                page.source_map_file_id,
                page.text_hash,
                dump_text_anchors(page.text_anchors),
                page.text_anchor_baseline_text,
                dump_text_anchors(page.text_anchor_baseline_anchors),
                page.status,
                page.status,
                page.error_message,
                page.omr_file_id,
                page.original_musicxml,
                page.working_musicxml
                if replace_working_musicxml
                else (page.working_musicxml or None),
                dump_string_list(page.deleted_source_ids),
                dump_string_dict(page.recognition_candidate_selections),
                page.id,
            ),
        )
        conn.execute(
            "UPDATE history_page SET engine_version = ? WHERE id = ?",
            (PUBLICATION_ENGINE_VERSION if page.svg_file_id else "", page.id),
        )

    def save_batch(
        self,
        batch_id: int,
        pages: list[HistoryPage],
        *,
        jianpu_text: str,
        source: str,
        render_page_file_ids: list[str],
        render_page_ocr_texts: list[HistoryRenderPageOcrText],
        render_output_stale: bool,
        render_layout_key: str,
        render_layout_override: A4LayoutRequest | None = None,
        expected: BatchSaveExpectation | None = None,
        pending_jianpu_page_ids: list[int] | None = None,
    ) -> HistoryBatch | None:
        with closing(self._connect()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                batch_row = conn.execute(
                    "SELECT * FROM history_batch WHERE id = ?", (batch_id,)
                ).fetchone()
                if not batch_row:
                    conn.rollback()
                    return None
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
                    != expected_ids.intersection(
                        json.loads(batch_row["pending_jianpu_page_ids"])
                    )
                    or [page.model_dump() for page in expected.pages]
                    != [_page_save_version(row) for row in current_pages]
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
                if source == "save":
                    pending_jianpu_page_ids = _keep_transcription_edits(
                        batch_row, jianpu_text, current_pages, pending_jianpu_page_ids
                    )
                for page in pages:
                    self._save_page_locked(
                        conn,
                        page,
                        replace_working_musicxml=bool(batch_row["manual_jianpu_id"]),
                    )
                conn.execute(
                    """
                    UPDATE history_batch
                    SET jianpu_text = ?, render_page_file_ids = ?,
                        pending_jianpu_page_ids = COALESCE(?, pending_jianpu_page_ids),
                        render_page_ocr_texts = ?, render_output_stale = ?,
                        engine_version = ?, render_layout_key = ?,
                        render_layout_override = ?
                    WHERE id = ?
                    """,
                    (
                        jianpu_text,
                        dump_string_list(render_page_file_ids),
                        json.dumps(pending_jianpu_page_ids)
                        if pending_jianpu_page_ids is not None
                        else None,
                        dump_render_page_ocr_texts(render_page_ocr_texts),
                        int(render_output_stale),
                        PUBLICATION_ENGINE_VERSION if render_page_file_ids else "",
                        render_layout_key if render_page_file_ids else "",
                        dump_render_layout_override(render_layout_override),
                        batch_id,
                    ),
                )
                self._refresh_batch_status(conn, batch_id)
                if source != "auto":
                    self._push_snapshot_locked(conn, batch_id, jianpu_text, source)
            except Exception:
                conn.rollback()
                raise
            else:
                conn.commit()
            saved_row = conn.execute(
                "SELECT * FROM history_batch WHERE id = ?", (batch_id,)
            ).fetchone()
            return self._row_to_batch(conn, saved_row)

    def update_batch_render_state(
        self,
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
        with closing(self._connect()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT * FROM history_batch WHERE id = ?", (batch_id,)
            ).fetchone()
            if not row:
                return None
            if expected_render_state_revision is not None:
                current = self._row_to_batch(conn, row, include_musicxml=False)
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
            conn.commit()
            if not load_batch:
                return HistoryBatch(
                    id=batch_id,
                    render_page_file_ids=list(render_page_file_ids),
                    engine_version=(
                        PUBLICATION_ENGINE_VERSION if render_page_file_ids else ""
                    ),
                    render_layout_key=render_layout_key if render_page_file_ids else "",
                    render_layout_override=render_layout_override,
                    render_page_ocr_texts=list(render_page_ocr_texts),
                    render_output_stale=render_output_stale,
                )
            row = conn.execute(
                "SELECT * FROM history_batch WHERE id = ?", (batch_id,)
            ).fetchone()
            return self._row_to_batch(conn, row)

    def list_snapshots(self, batch_id: int) -> list[JianpuSnapshot]:
        with closing(self._connect()) as conn, conn:
            rows = conn.execute(
                "SELECT id, batch_id, jianpu_text, source, created_at "
                "FROM history_jianpu_snapshot WHERE batch_id = ? "
                "ORDER BY id DESC LIMIT ?",
                (batch_id, _MAX_SNAPSHOTS),
            ).fetchall()
            return [self._row_to_snapshot(r) for r in rows]

    @staticmethod
    def _row_to_snapshot(row: sqlite3.Row) -> JianpuSnapshot:
        return JianpuSnapshot(
            id=row["id"],
            batch_id=row["batch_id"],
            jianpu_text=row["jianpu_text"],
            source=row["source"],
            created_at=row["created_at"],
        )

    def update_page(
        self,
        page_id: int,
        *,
        input_file_name: str | None = None,
        input_file_id: str | None = None,
        source_rotation: Literal[0, 90, 180, 270] | None = None,
        task_id: str | None = None,
        jianpu_text: str | None = None,
        ocr_text: str | None = None,
        text_attachments: list[SourceTextAttachment] | None = None,
        svg_file_id: str | None = None,
        engine_version: str | None = None,
        document_revision: str | None = None,
        overlay_svg_file_id: str | None = None,
        overlay_file_id: str | None = None,
        source_map_file_id: str | None = None,
        text_hash: str | None = None,
        text_anchors: list[TextAnchor] | None = None,
        text_anchor_baseline_text: str | None = None,
        text_anchor_baseline_anchors: list[TextAnchor] | None = None,
        musicxml_file_id: str | None = None,
        status: str | None = None,
        error_message: str | None = None,
        omr_file_id: str | None = None,
        original_musicxml: str | None = None,
        working_musicxml: str | None = None,
        deleted_source_ids: list[str] | None = None,
        recognition_candidate_selections: dict[str, str] | None = None,
    ) -> HistoryPage | None:
        updates: list[str] = []
        values: list[str | int | None] = []
        for field, value in (
            ("input_file_name", input_file_name),
            ("input_file_id", input_file_id),
            ("source_rotation", source_rotation),
            ("task_id", task_id),
            ("jianpu_text", jianpu_text),
            ("ocr_text", ocr_text),
            (
                "text_attachments",
                dump_text_attachments(text_attachments)
                if text_attachments is not None
                else None,
            ),
            ("svg_file_id", svg_file_id),
            ("engine_version", engine_version),
            ("document_revision", document_revision),
            ("overlay_svg_file_id", overlay_svg_file_id),
            ("overlay_file_id", overlay_file_id),
            ("source_map_file_id", source_map_file_id),
            ("text_hash", text_hash),
            (
                "text_anchors",
                dump_text_anchors(text_anchors) if text_anchors is not None else None,
            ),
            ("text_anchor_baseline_text", text_anchor_baseline_text),
            (
                "text_anchor_baseline_anchors",
                dump_text_anchors(text_anchor_baseline_anchors)
                if text_anchor_baseline_anchors is not None
                else None,
            ),
            ("musicxml_file_id", musicxml_file_id),
            ("status", status),
            ("error_message", error_message),
            ("omr_file_id", omr_file_id),
            ("original_musicxml", original_musicxml),
            ("working_musicxml", working_musicxml),
            (
                "deleted_source_ids",
                dump_string_list(deleted_source_ids)
                if deleted_source_ids is not None
                else None,
            ),
            (
                "recognition_candidate_selections",
                dump_string_dict(recognition_candidate_selections)
                if recognition_candidate_selections is not None
                else None,
            ),
        ):
            if value is not None:
                updates.append(f"{field} = ?")
                values.append(value)
        with closing(self._connect()) as conn, conn:
            exists = conn.execute(
                "SELECT id, batch_id, completed_at FROM history_page WHERE id = ?",
                (page_id,),
            ).fetchone()
            if not exists:
                return None
            if status in ("completed", "failed") and not exists["completed_at"]:
                updates.append("completed_at = datetime('now', 'localtime')")
            if updates:
                values.append(page_id)
                conn.execute(
                    f"UPDATE history_page SET {', '.join(updates)} WHERE id = ?",
                    values,
                )
                if svg_file_id is not None:
                    conn.execute(
                        "UPDATE history_page SET engine_version = ? WHERE id = ?",
                        (PUBLICATION_ENGINE_VERSION, page_id),
                    )
                self._refresh_batch_status(conn, exists["batch_id"])
                conn.commit()
            row = conn.execute(
                "SELECT * FROM history_page WHERE id = ?", (page_id,)
            ).fetchone()
            return row_to_page(row)

    def reorder_pages(
        self,
        batch_id: int,
        jianpu_text: str,
        page_orders: list[tuple[int, str]],
    ) -> HistoryBatch | None:
        with closing(self._connect()) as conn, conn:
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
            conn.commit()

            row = conn.execute(
                "SELECT * FROM history_batch WHERE id = ?", (batch_id,)
            ).fetchone()
            return self._row_to_batch(conn, row)

    def delete_batch(self, batch_id: int) -> bool:
        with closing(self._connect()) as conn, conn:
            cursor = conn.execute("DELETE FROM history_batch WHERE id = ?", (batch_id,))
            conn.commit()
            return cursor.rowcount > 0

    def delete_all(self) -> int:
        with closing(self._connect()) as conn, conn:
            cursor = conn.execute("DELETE FROM history_batch")
            conn.commit()
            return cursor.rowcount

    def _refresh_batch_status(self, conn: sqlite3.Connection, batch_id: int) -> None:
        rows = conn.execute(
            "SELECT status FROM history_page WHERE batch_id = ?", (batch_id,)
        ).fetchall()
        status = _batch_status([row["status"] for row in rows])
        conn.execute(
            "UPDATE history_batch SET status = ?, page_count = ? WHERE id = ?",
            (status, len(rows), batch_id),
        )

    def _row_to_batch(
        self,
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


def _page_save_version(row: sqlite3.Row) -> dict[str, object]:
    version = dict(row)
    version["working_musicxml_sha256"] = working_musicxml_sha256(
        version.pop("working_musicxml") or ""
    )
    return version


def _keep_transcription_edits(
    batch: sqlite3.Row,
    text: str,
    pages: list[sqlite3.Row],
    pending_ids: list[int] | None,
) -> list[int] | None:
    waiting = {
        index: page["page_id"]
        for index, page in enumerate(pages, start=1)
        if page["status"] == "transcription_pending"
    }
    if not waiting:
        return pending_ids

    previously_pending = set(json.loads(batch["pending_jianpu_page_ids"]))
    retain = previously_pending.intersection(waiting.values())
    if batch["jianpu_text"] != text:
        cleared = pages_with_jianpu_body(batch["jianpu_text"]) - pages_with_jianpu_body(
            text
        )
        retain.update(
            page_id for number, page_id in waiting.items() if number in cleared
        )
    if not retain:
        return pending_ids

    pending = previously_pending if pending_ids is None else set(pending_ids)
    pending.update(retain)
    return [page["page_id"] for page in pages if page["page_id"] in pending]


def _batch_status(statuses: list[str]) -> str:
    active_statuses = {"pending", "processing"}
    known_statuses = {
        "completed",
        "failed",
        "unrecognized",
        "transcription_pending",
        *active_statuses,
    }
    if any(status == "failed" or status not in known_statuses for status in statuses):
        return "failed"
    if any(status in active_statuses for status in statuses):
        return "processing"
    if "transcription_pending" in statuses:
        return "waiting"
    return "completed"
