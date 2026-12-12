from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path
from typing import Literal

from ...models.common.errors import HistoryWriteConflict
from ...models.common.messages import LocalizedMessage, original, technical
from ...models.common.paths import LEGACY_WORK_DIR, USER_WORK_DIR
from ...models.common.types import IMAGE_SUFFIXES
from ...models.convert.schemas import MusicXmlNotationOptions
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
from ..storage import migrate_legacy_sqlite

DEFAULT_DB_PATH = USER_WORK_DIR / "history.db"
LEGACY_DB_PATH = LEGACY_WORK_DIR / "history.db"
# v16 removes the recognition timeline tables used by development builds.
_SCHEMA_VERSION = 20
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
        if db_path is None:
            migrate_legacy_sqlite(self.db_path, LEGACY_DB_PATH)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._backup_before_migration()
        self._init_db()

    def _backup_before_migration(self) -> None:
        if not self.db_path.exists():
            return
        with sqlite3.connect(str(self.db_path)) as source:
            version = int(source.execute("PRAGMA user_version").fetchone()[0])
            if version >= _SCHEMA_VERSION:
                return
            backup_path = self.db_path.with_suffix(f".v{version}.bak")
            if backup_path.exists():
                return
            with sqlite3.connect(str(backup_path)) as target:
                source.backup(target)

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

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                if self._table_exists(conn, "history_batch"):
                    self._migrate_db(conn)
                else:
                    self._create_tables(conn)
                    self._drop_legacy_history_tables(conn)
                    self._ensure_indexes(conn)
                    conn.execute(f"PRAGMA user_version = {_SCHEMA_VERSION}")
            except Exception:
                conn.rollback()
                raise
            else:
                conn.commit()

    @staticmethod
    def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
        return (
            conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name = ?",
                (table_name,),
            ).fetchone()
            is not None
        )

    @staticmethod
    def _create_tables(conn: sqlite3.Connection) -> None:
        conn.execute(
            """
            CREATE TABLE history_batch (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                display_name TEXT,
                created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
                page_count INTEGER NOT NULL DEFAULT 0,
                jianpu_text TEXT NOT NULL DEFAULT '',
                manual_jianpu_id TEXT,
                pending_jianpu_page_ids TEXT NOT NULL DEFAULT '[]',
                render_page_file_ids TEXT NOT NULL DEFAULT '[]',
                render_page_ocr_texts TEXT NOT NULL DEFAULT '[]',
                render_output_stale INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'completed'
                ,engine_version TEXT NOT NULL DEFAULT ''
                ,document_revision TEXT NOT NULL DEFAULT ''
                ,render_layout_key TEXT NOT NULL DEFAULT ''
                ,render_layout_override TEXT DEFAULT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE history_page (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                batch_id INTEGER NOT NULL REFERENCES history_batch(id) ON DELETE CASCADE,
                display_name TEXT,
                input_file_name TEXT NOT NULL DEFAULT '',
                input_file_id TEXT NOT NULL DEFAULT '',
                source_document_file_id TEXT NOT NULL DEFAULT '',
                source_document_name TEXT NOT NULL DEFAULT '',
                source_page_index INTEGER NOT NULL DEFAULT -1,
                source_rotation INTEGER NOT NULL DEFAULT 0,
                task_id TEXT NOT NULL DEFAULT '',
                musicxml_file_id TEXT NOT NULL DEFAULT '',
                notation_options TEXT,
                jianpu_text TEXT NOT NULL DEFAULT '',
                ocr_text TEXT NOT NULL DEFAULT '',
                text_attachments TEXT NOT NULL DEFAULT '[]',
                svg_file_id TEXT NOT NULL DEFAULT '',
                overlay_svg_file_id TEXT NOT NULL DEFAULT '',
                overlay_file_id TEXT NOT NULL DEFAULT '',
                source_map_file_id TEXT NOT NULL DEFAULT '',
                text_hash TEXT NOT NULL DEFAULT '',
                text_anchors TEXT NOT NULL DEFAULT '[]',
                text_anchor_baseline_text TEXT NOT NULL DEFAULT '',
                text_anchor_baseline_anchors TEXT NOT NULL DEFAULT '[]',
                status TEXT NOT NULL DEFAULT 'completed',
                error_message TEXT NOT NULL DEFAULT '',
                issues_json TEXT,
                completed_at TEXT NOT NULL DEFAULT '',
                position INTEGER NOT NULL DEFAULT 0
                ,engine_version TEXT NOT NULL DEFAULT ''
                ,document_revision TEXT NOT NULL DEFAULT ''
                ,omr_file_id TEXT NOT NULL DEFAULT ''
                ,original_musicxml TEXT NOT NULL DEFAULT ''
                ,working_musicxml TEXT NOT NULL DEFAULT ''
                ,deleted_source_ids TEXT NOT NULL DEFAULT '[]'
                ,recognition_candidate_selections TEXT NOT NULL DEFAULT '{}'
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE history_jianpu_snapshot (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                batch_id INTEGER NOT NULL REFERENCES history_batch(id) ON DELETE CASCADE,
                jianpu_text TEXT NOT NULL DEFAULT '',
                source TEXT NOT NULL DEFAULT 'save',
                created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
            )
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_jianpu_snapshot_batch_id_id
            ON history_jianpu_snapshot(batch_id, id DESC)
            """
        )

    def count_batches(self) -> int:
        with self._connect() as conn:
            return int(conn.execute("SELECT COUNT(*) FROM history_batch").fetchone()[0])

    def list_batch_summaries(
        self, *, limit: int | None = None, before_id: int | None = None
    ) -> list[HistoryBatchSummary]:
        cursor_filter = "WHERE b.id < ?" if before_id is not None else ""
        params = (() if before_id is None else (before_id,)) + (
            -1 if limit is None else limit,
        )
        summaries: dict[int, HistoryBatchSummary] = {}
        with self._connect() as conn:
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
        with self._connect() as conn:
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
            self._row_to_batch_rows(
                batch_row,
                pages_by_batch.get(int(batch_row["id"]), []),
            )
            for batch_row in batch_rows
        ]

    def referenced_file_ids(self) -> set[str]:
        """Return every upload file ID retained by history records."""
        referenced: set[str] = set()
        with self._connect() as conn:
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
            referenced.update(_load_render_page_file_ids(row["render_page_file_ids"]))
        return referenced

    def get_batch(
        self, batch_id: int, *, include_musicxml: bool = True
    ) -> HistoryBatch | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM history_batch WHERE id = ?", (batch_id,)
            ).fetchone()
            if not row:
                return None
            return self._row_to_batch(conn, row, include_musicxml=include_musicxml)

    def get_page(self, page_id: int) -> HistoryPage | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM history_page WHERE id = ?", (page_id,)
            ).fetchone()
            if not row:
                return None
            return self._row_to_page(row)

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
        with self._connect() as conn:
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
        with self._connect() as conn:
            cursor = conn.execute(
                "UPDATE history_page SET display_name = ? WHERE id = ?",
                (name, page_id),
            )
            return cursor.rowcount == 1

    def get_manual_jianpu_batch(self, manual_jianpu_id: str) -> HistoryBatch | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM history_batch WHERE manual_jianpu_id = ?",
                (manual_jianpu_id,),
            ).fetchone()
            return self._row_to_batch(conn, row) if row else None

    def restore_page_musicxml(
        self, page_id: int, file_id: str, original: str
    ) -> HistoryPage | None:
        with self._connect() as conn:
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
            return self._row_to_page(row) if row else None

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
        with self._connect() as conn:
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
                    _dump_render_page_file_ids(render_page_file_ids or []),
                    _dump_render_page_ocr_texts(render_page_ocr_texts or []),
                    int(render_output_stale),
                    PUBLICATION_ENGINE_VERSION if render_page_file_ids else "",
                    render_layout_key if render_page_file_ids else "",
                    _dump_render_layout_override(render_layout_override),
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
                        _dump_text_attachments(page.text_attachments),
                        page.overlay_file_id,
                        page.source_map_file_id,
                        page.text_hash,
                        _dump_text_anchors(page.text_anchors),
                        page.text_anchor_baseline_text,
                        _dump_text_anchors(page.text_anchor_baseline_anchors),
                        page.status,
                        _dump_issues(page.error_message),
                        page.completed_at,
                        index,
                        page.omr_file_id,
                        page.original_musicxml,
                        page.working_musicxml,
                        _dump_string_list(page.deleted_source_ids),
                        _dump_string_dict(page.recognition_candidate_selections),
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
        with self._connect() as conn:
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
        with self._connect() as conn:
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
                issues_json = ?, omr_file_id = ?,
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
                _dump_text_attachments(page.text_attachments),
                page.svg_file_id,
                page.overlay_file_id,
                page.source_map_file_id,
                page.text_hash,
                _dump_text_anchors(page.text_anchors),
                page.text_anchor_baseline_text,
                _dump_text_anchors(page.text_anchor_baseline_anchors),
                page.status,
                page.status,
                _dump_issues(page.error_message),
                page.omr_file_id,
                page.original_musicxml,
                page.working_musicxml
                if replace_working_musicxml
                else (page.working_musicxml or None),
                _dump_string_list(page.deleted_source_ids),
                _dump_string_dict(page.recognition_candidate_selections),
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
        load_batch: bool = True,
        expected: BatchSaveExpectation | None = None,
        pending_jianpu_page_ids: list[int] | None = None,
    ) -> HistoryBatch | None:
        with self._connect() as conn:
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
                        _dump_render_page_file_ids(render_page_file_ids),
                        json.dumps(pending_jianpu_page_ids)
                        if pending_jianpu_page_ids is not None
                        else None,
                        _dump_render_page_ocr_texts(render_page_ocr_texts),
                        int(render_output_stale),
                        PUBLICATION_ENGINE_VERSION if render_page_file_ids else "",
                        render_layout_key if render_page_file_ids else "",
                        _dump_render_layout_override(render_layout_override),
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
        with self._connect() as conn:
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
                    _dump_render_page_file_ids(render_page_file_ids),
                    _dump_render_page_ocr_texts(render_page_ocr_texts),
                    int(render_output_stale),
                    PUBLICATION_ENGINE_VERSION if render_page_file_ids else "",
                    render_layout_key if render_page_file_ids else "",
                    _dump_render_layout_override(render_layout_override),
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
        with self._connect() as conn:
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
        error_message: list[LocalizedMessage] | None = None,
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
                _dump_text_attachments(text_attachments)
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
                _dump_text_anchors(text_anchors) if text_anchors is not None else None,
            ),
            ("text_anchor_baseline_text", text_anchor_baseline_text),
            (
                "text_anchor_baseline_anchors",
                _dump_text_anchors(text_anchor_baseline_anchors)
                if text_anchor_baseline_anchors is not None
                else None,
            ),
            ("musicxml_file_id", musicxml_file_id),
            ("status", status),
            (
                "issues_json",
                _dump_issues(error_message) if error_message is not None else None,
            ),
            ("omr_file_id", omr_file_id),
            ("original_musicxml", original_musicxml),
            ("working_musicxml", working_musicxml),
            (
                "deleted_source_ids",
                _dump_string_list(deleted_source_ids)
                if deleted_source_ids is not None
                else None,
            ),
            (
                "recognition_candidate_selections",
                _dump_string_dict(recognition_candidate_selections)
                if recognition_candidate_selections is not None
                else None,
            ),
        ):
            if value is not None:
                updates.append(f"{field} = ?")
                values.append(value)
        with self._connect() as conn:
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
            return self._row_to_page(row)

    def reorder_pages(
        self,
        batch_id: int,
        jianpu_text: str,
        page_orders: list[tuple[int, str]],
    ) -> HistoryBatch | None:
        with self._connect() as conn:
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
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM history_batch WHERE id = ?", (batch_id,))
            conn.commit()
            return cursor.rowcount > 0

    def delete_all(self) -> int:
        with self._connect() as conn:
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

    @staticmethod
    def _migrate_db(conn: sqlite3.Connection) -> None:
        version = int(conn.execute("PRAGMA user_version").fetchone()[0])
        if version > _SCHEMA_VERSION:
            raise RuntimeError(
                "History database schema is newer than this application "
                f"(database={version}, supported={_SCHEMA_VERSION})"
            )
        conn.execute("DROP TABLE IF EXISTS history_recognition_event")
        conn.execute("DROP TABLE IF EXISTS history_recognition_attempt")
        if version == _SCHEMA_VERSION:
            HistoryDao._ensure_indexes(conn)
            return

        columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(history_page)").fetchall()
        }
        if "issues_json" not in columns:
            conn.execute("ALTER TABLE history_page ADD COLUMN issues_json TEXT")
        if "display_name" not in columns:
            conn.execute("ALTER TABLE history_page ADD COLUMN display_name TEXT")
        if "ocr_text" not in columns:
            conn.execute(
                "ALTER TABLE history_page ADD COLUMN ocr_text TEXT NOT NULL DEFAULT ''"
            )
        if "notation_options" not in columns:
            conn.execute("ALTER TABLE history_page ADD COLUMN notation_options TEXT")
        for column, definition in (
            ("source_document_file_id", "TEXT NOT NULL DEFAULT ''"),
            ("source_document_name", "TEXT NOT NULL DEFAULT ''"),
            ("source_page_index", "INTEGER NOT NULL DEFAULT -1"),
            ("source_rotation", "INTEGER NOT NULL DEFAULT 0"),
        ):
            if column not in columns:
                conn.execute(
                    f"ALTER TABLE history_page ADD COLUMN {column} {definition}"
                )
        if "task_id" not in columns:
            conn.execute(
                "ALTER TABLE history_page ADD COLUMN task_id TEXT NOT NULL DEFAULT ''"
            )
        if "completed_at" not in columns:
            conn.execute(
                "ALTER TABLE history_page ADD COLUMN completed_at TEXT NOT NULL DEFAULT ''"
            )
        if "position" not in columns:
            conn.execute(
                "ALTER TABLE history_page ADD COLUMN position INTEGER NOT NULL DEFAULT 0"
            )
            conn.execute(
                """
                UPDATE history_page
                SET position = (
                    SELECT COUNT(*)
                    FROM history_page AS p2
                    WHERE p2.batch_id = history_page.batch_id
                      AND p2.id < history_page.id
                )
                """
            )
        if "overlay_svg_file_id" not in columns:
            conn.execute(
                "ALTER TABLE history_page ADD COLUMN overlay_svg_file_id TEXT NOT NULL DEFAULT ''"
            )
        for column, definition in (
            ("overlay_file_id", "TEXT NOT NULL DEFAULT ''"),
            ("source_map_file_id", "TEXT NOT NULL DEFAULT ''"),
            ("text_hash", "TEXT NOT NULL DEFAULT ''"),
            ("text_anchors", "TEXT NOT NULL DEFAULT '[]'"),
            ("text_anchor_baseline_text", "TEXT NOT NULL DEFAULT ''"),
            ("text_anchor_baseline_anchors", "TEXT NOT NULL DEFAULT '[]'"),
            ("text_attachments", "TEXT NOT NULL DEFAULT '[]'"),
        ):
            if column not in columns:
                conn.execute(
                    f"ALTER TABLE history_page ADD COLUMN {column} {definition}"
                )
        if version < 9:
            conn.execute(
                """
                UPDATE history_page
                SET text_anchor_baseline_text = jianpu_text,
                    text_anchor_baseline_anchors = text_anchors
                """
            )
        batch_columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(history_batch)").fetchall()
        }
        if "display_name" not in batch_columns:
            conn.execute("ALTER TABLE history_batch ADD COLUMN display_name TEXT")
        if "render_page_file_ids" not in batch_columns:
            conn.execute(
                "ALTER TABLE history_batch ADD COLUMN render_page_file_ids TEXT NOT NULL DEFAULT '[]'"
            )
        if "jianpu_text" not in batch_columns:
            conn.execute(
                "ALTER TABLE history_batch ADD COLUMN jianpu_text TEXT NOT NULL DEFAULT ''"
            )
        if "manual_jianpu_id" not in batch_columns:
            conn.execute("ALTER TABLE history_batch ADD COLUMN manual_jianpu_id TEXT")
        if "pending_jianpu_page_ids" not in batch_columns:
            conn.execute(
                "ALTER TABLE history_batch ADD COLUMN pending_jianpu_page_ids TEXT NOT NULL DEFAULT '[]'"
            )
        if "render_page_ocr_texts" not in batch_columns:
            conn.execute(
                "ALTER TABLE history_batch ADD COLUMN render_page_ocr_texts TEXT NOT NULL DEFAULT '[]'"
            )
        if "render_output_stale" not in batch_columns:
            conn.execute(
                "ALTER TABLE history_batch ADD COLUMN render_output_stale INTEGER NOT NULL DEFAULT 0"
            )
        if "engine_version" not in columns:
            conn.execute(
                "ALTER TABLE history_page ADD COLUMN engine_version TEXT NOT NULL DEFAULT ''"
            )
        if "document_revision" not in columns:
            conn.execute(
                "ALTER TABLE history_page ADD COLUMN document_revision TEXT NOT NULL DEFAULT ''"
            )
        if "engine_version" not in batch_columns:
            conn.execute(
                "ALTER TABLE history_batch ADD COLUMN engine_version TEXT NOT NULL DEFAULT ''"
            )
        if "document_revision" not in batch_columns:
            conn.execute(
                "ALTER TABLE history_batch ADD COLUMN document_revision TEXT NOT NULL DEFAULT ''"
            )
        if "render_layout_key" not in batch_columns:
            conn.execute(
                "ALTER TABLE history_batch ADD COLUMN render_layout_key TEXT NOT NULL DEFAULT ''"
            )
        if "render_layout_override" not in batch_columns:
            conn.execute(
                "ALTER TABLE history_batch ADD COLUMN render_layout_override TEXT DEFAULT NULL"
            )
        if "omr_file_id" not in columns:
            conn.execute(
                "ALTER TABLE history_page ADD COLUMN omr_file_id TEXT NOT NULL DEFAULT ''"
            )
        if "original_musicxml" not in columns:
            conn.execute(
                "ALTER TABLE history_page ADD COLUMN original_musicxml TEXT NOT NULL DEFAULT ''"
            )
        if "working_musicxml" not in columns:
            conn.execute(
                "ALTER TABLE history_page ADD COLUMN working_musicxml TEXT NOT NULL DEFAULT ''"
            )
        if "deleted_source_ids" not in columns:
            conn.execute(
                "ALTER TABLE history_page ADD COLUMN deleted_source_ids TEXT NOT NULL DEFAULT '[]'"
            )
        if "recognition_candidate_selections" not in columns:
            conn.execute(
                "ALTER TABLE history_page ADD COLUMN recognition_candidate_selections TEXT NOT NULL DEFAULT '{}'"
            )
        if version < 2:
            conn.execute(
                "UPDATE history_page SET svg_file_id = '', engine_version = ''"
            )
            conn.execute(
                "UPDATE history_batch SET render_page_file_ids = '[]', engine_version = ''"
            )
        if version < 5:
            HistoryDao._clear_history_for_v5(conn)
        if version < 8:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS history_jianpu_snapshot (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    batch_id INTEGER NOT NULL REFERENCES history_batch(id) ON DELETE CASCADE,
                    jianpu_text TEXT NOT NULL DEFAULT '',
                    source TEXT NOT NULL DEFAULT 'save',
                    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_jianpu_snapshot_batch_id_id
                ON history_jianpu_snapshot(batch_id, id DESC)
                """
            )
        if version < 19:
            HistoryDao._deduplicate_batch_names(conn)
        HistoryDao._ensure_indexes(conn)
        conn.execute(f"PRAGMA user_version = {_SCHEMA_VERSION}")

    @staticmethod
    def _clear_history_for_v5(conn: sqlite3.Connection) -> None:
        conn.execute("DELETE FROM history_page")
        conn.execute("DELETE FROM history_batch")
        if HistoryDao._table_exists(conn, "sqlite_sequence"):
            conn.execute(
                "DELETE FROM sqlite_sequence WHERE name IN ('history_page', 'history_batch')"
            )
        columns = {
            row["name"] for row in conn.execute("PRAGMA table_info(history_page)")
        }
        if "start_measure_number" in columns:
            conn.execute("ALTER TABLE history_page DROP COLUMN start_measure_number")
        HistoryDao._drop_legacy_history_tables(conn)

    @staticmethod
    def _deduplicate_batch_names(conn: sqlite3.Connection) -> None:
        names = [
            (
                row["id"],
                (row["display_name"] or "").strip()
                or (row["first_file_name"] or "").strip()
                or _DEFAULT_BATCH_NAME,
            )
            for row in conn.execute(_BATCH_NAME_CANDIDATES + " ORDER BY b.id")
        ]
        reserved = {name.casefold() for _, name in names}
        assigned: set[str] = set()
        for batch_id, name in names:
            if name.casefold() in assigned:
                name = _available_batch_name(name, reserved)
                reserved.add(name.casefold())
            assigned.add(name.casefold())
            conn.execute(
                "UPDATE history_batch SET display_name = ? WHERE id = ?",
                (name, batch_id),
            )

    @staticmethod
    def _drop_legacy_history_tables(conn: sqlite3.Connection) -> None:
        conn.execute("DROP TABLE IF EXISTS history")
        conn.execute("DROP TABLE IF EXISTS history_legacy_backup")

    @staticmethod
    def _ensure_indexes(conn: sqlite3.Connection) -> None:
        conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_history_batch_display_name "
            "ON history_batch(display_name COLLATE NOCASE)"
        )
        conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_history_manual_jianpu_id "
            "ON history_batch(manual_jianpu_id)"
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_history_page_batch_id_id
            ON history_page(batch_id, id)
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_jianpu_snapshot_batch_id_id
            ON history_jianpu_snapshot(batch_id, id DESC)
            """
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
        return self._row_to_batch_rows(row, page_rows)

    def _row_to_batch_rows(
        self,
        row: sqlite3.Row,
        page_rows: list[sqlite3.Row],
    ) -> HistoryBatch:
        batch = HistoryBatch(
            id=row["id"],
            display_name=row["display_name"],
            created_at=row["created_at"],
            page_count=row["page_count"],
            status=row["status"],
            jianpu_text=row["jianpu_text"] if "jianpu_text" in row.keys() else "",
            manual_jianpu_id=row["manual_jianpu_id"],
            render_page_file_ids=_load_render_page_file_ids(
                row["render_page_file_ids"]
                if "render_page_file_ids" in row.keys()
                else "[]"
            ),
            render_page_ocr_texts=_load_render_page_ocr_texts(
                row["render_page_ocr_texts"]
                if "render_page_ocr_texts" in row.keys()
                else "[]"
            ),
            render_output_stale=bool(
                row["render_output_stale"] if "render_output_stale" in row.keys() else 0
            ),
            engine_version=(
                row["engine_version"] if "engine_version" in row.keys() else ""
            ),
            render_layout_key=(
                row["render_layout_key"] if "render_layout_key" in row.keys() else ""
            ),
            render_layout_override=_load_render_layout_override(
                row["render_layout_override"]
                if "render_layout_override" in row.keys()
                else None
            ),
            document_revision=(
                row["document_revision"] if "document_revision" in row.keys() else ""
            ),
        )
        batch.pages = [self._row_to_page(pr) for pr in page_rows]
        pending_ids = set(json.loads(row["pending_jianpu_page_ids"]))
        batch.pending_jianpu_page_ids = [
            page.id for page in batch.pages if page.id in pending_ids
        ]
        return batch

    @staticmethod
    def _row_to_page(row: sqlite3.Row) -> HistoryPage:
        return HistoryPage(
            id=row["id"],
            batch_id=row["batch_id"],
            display_name=row["display_name"],
            input_file_name=row["input_file_name"],
            input_file_id=row["input_file_id"],
            source_document_file_id=(
                row["source_document_file_id"]
                if "source_document_file_id" in row.keys()
                else ""
            ),
            source_document_name=(
                row["source_document_name"]
                if "source_document_name" in row.keys()
                else ""
            ),
            source_page_index=(
                row["source_page_index"] if "source_page_index" in row.keys() else -1
            ),
            source_rotation=(
                row["source_rotation"] if "source_rotation" in row.keys() else 0
            ),
            task_id=row["task_id"] if "task_id" in row.keys() else "",
            musicxml_file_id=row["musicxml_file_id"],
            notation_options=(
                MusicXmlNotationOptions.model_validate_json(row["notation_options"])
                if "notation_options" in row.keys() and row["notation_options"]
                else None
            ),
            jianpu_text=row["jianpu_text"],
            ocr_text=row["ocr_text"] if "ocr_text" in row.keys() else "",
            text_attachments=_load_text_attachments(
                row["text_attachments"] if "text_attachments" in row.keys() else "[]"
            ),
            svg_file_id=row["svg_file_id"],
            engine_version=(
                row["engine_version"] if "engine_version" in row.keys() else ""
            ),
            document_revision=(
                row["document_revision"] if "document_revision" in row.keys() else ""
            ),
            overlay_svg_file_id=row["overlay_svg_file_id"]
            if "overlay_svg_file_id" in row.keys()
            else "",
            overlay_file_id=(
                row["overlay_file_id"] if "overlay_file_id" in row.keys() else ""
            ),
            source_map_file_id=(
                row["source_map_file_id"] if "source_map_file_id" in row.keys() else ""
            ),
            text_hash=row["text_hash"] if "text_hash" in row.keys() else "",
            text_anchors=_load_text_anchors(
                row["text_anchors"] if "text_anchors" in row.keys() else "[]"
            ),
            text_anchor_baseline_text=(
                row["text_anchor_baseline_text"]
                if "text_anchor_baseline_text" in row.keys()
                else ""
            ),
            text_anchor_baseline_anchors=_load_text_anchors(
                row["text_anchor_baseline_anchors"]
                if "text_anchor_baseline_anchors" in row.keys()
                else "[]"
            ),
            status=row["status"],
            error_message=_load_issues(row),
            completed_at=row["completed_at"] if "completed_at" in row.keys() else "",
            position=row["position"] if "position" in row.keys() else 0,
            omr_file_id=row["omr_file_id"] if "omr_file_id" in row.keys() else "",
            original_musicxml=(
                row["original_musicxml"] if "original_musicxml" in row.keys() else ""
            ),
            working_musicxml=(
                row["working_musicxml"] if "working_musicxml" in row.keys() else ""
            ),
            deleted_source_ids=_load_string_list(
                row["deleted_source_ids"]
                if "deleted_source_ids" in row.keys()
                else "[]"
            ),
            recognition_candidate_selections=_load_string_dict(
                row["recognition_candidate_selections"]
                if "recognition_candidate_selections" in row.keys()
                else "{}"
            ),
        )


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


def _dump_render_layout_override(layout: A4LayoutRequest | None) -> str | None:
    if layout is None:
        return None
    return json.dumps(layout.model_dump(mode="json"), ensure_ascii=False)


def _load_render_layout_override(payload: str | None) -> A4LayoutRequest | None:
    if not payload:
        return None
    return A4LayoutRequest.model_validate(json.loads(payload))


def _dump_render_page_file_ids(file_ids: list[str]) -> str:
    return _dump_string_list(file_ids)


def _load_render_page_file_ids(payload: str) -> list[str]:
    return _load_string_list(payload)


def _dump_string_list(items: list[str]) -> str:
    return json.dumps([item for item in items if item], ensure_ascii=False)


def _load_string_list(payload: str) -> list[str]:
    try:
        raw = json.loads(payload or "[]")
    except json.JSONDecodeError:
        return []
    if not isinstance(raw, list):
        return []
    return [str(item) for item in raw if str(item)]


def _dump_string_dict(items: dict[str, str]) -> str:
    return json.dumps(items, ensure_ascii=False, separators=(",", ":"))


def _load_string_dict(payload: str) -> dict[str, str]:
    try:
        raw = json.loads(payload or "{}")
    except json.JSONDecodeError:
        return {}
    if not isinstance(raw, dict):
        return {}
    return {
        str(key): str(value) for key, value in raw.items() if isinstance(value, str)
    }


def _dump_render_page_ocr_texts(items: list[HistoryRenderPageOcrText]) -> str:
    return json.dumps(
        [
            {"page_index": int(item.page_index), "ocr_text": item.ocr_text}
            for item in items
            if item.page_index >= 0
        ],
        ensure_ascii=False,
    )


def _load_render_page_ocr_texts(payload: str) -> list[HistoryRenderPageOcrText]:
    try:
        raw = json.loads(payload or "[]")
    except json.JSONDecodeError:
        return []
    if not isinstance(raw, list):
        return []
    items: list[HistoryRenderPageOcrText] = []
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        try:
            page_index = int(entry.get("page_index", -1))
        except (TypeError, ValueError):
            continue
        if page_index < 0:
            continue
        items.append(
            HistoryRenderPageOcrText(
                page_index=page_index,
                ocr_text=str(entry.get("ocr_text") or ""),
            )
        )
    return items


def _dump_text_anchors(items: list[TextAnchor]) -> str:
    return json.dumps(
        [item.model_dump() for item in items],
        ensure_ascii=False,
        separators=(",", ":"),
    )


def _load_text_anchors(payload: str) -> list[TextAnchor]:
    try:
        raw = json.loads(payload or "[]")
    except json.JSONDecodeError:
        return []
    if not isinstance(raw, list):
        return []
    anchors: list[TextAnchor] = []
    for item in raw:
        try:
            anchors.append(TextAnchor.model_validate(item))
        except ValueError:
            continue
    return anchors


def _dump_text_attachments(items: list[SourceTextAttachment]) -> str:
    return json.dumps(
        [item.model_dump() for item in items],
        ensure_ascii=False,
        separators=(",", ":"),
    )


def _load_text_attachments(payload: str) -> list[SourceTextAttachment]:
    try:
        raw = json.loads(payload or "[]")
    except json.JSONDecodeError:
        return []
    if not isinstance(raw, list):
        return []
    attachments: list[SourceTextAttachment] = []
    for item in raw:
        try:
            attachments.append(SourceTextAttachment.model_validate(item))
        except ValueError:
            continue
    return attachments


def _dump_issues(issues: list[LocalizedMessage]) -> str:
    return json.dumps(
        [m.model_dump(exclude_none=True) for m in issues], ensure_ascii=False
    )


def _load_issues(row: sqlite3.Row) -> list[LocalizedMessage]:
    # Only rows created before schema 20 use plain text. An empty list clears it.
    if row["issues_json"] is None:
        return [original(row["error_message"])] if row["error_message"] else []
    try:
        return [
            LocalizedMessage.model_validate(item)
            for item in json.loads(row["issues_json"])
        ]
    except (ValueError, TypeError):
        return [technical("issue.recovery", "Invalid history message")]
