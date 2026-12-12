"""历史数据库的连接与事务边界。整批保存必须在同一把写锁内完成版本校验、写页与快照。"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

from ...models.common.paths import USER_WORK_DIR
from ...models.history.entities import (
    HistoryBatch,
    HistoryBatchSummary,
    HistoryPage,
    HistoryRenderPageOcrText,
    JianpuSnapshot,
)
from ...models.history.schemas import BatchSaveExpectation, PageUpdate
from ...models.render.layout import PUBLICATION_ENGINE_VERSION, A4LayoutRequest
from . import batch_writes, names, page_writes, queries, reorder, snapshots
from .codecs import (
    dump_render_layout_override,
    dump_render_page_ocr_texts,
    dump_string_list,
)
from .names import allocate_batch_display_name
from .schema import initialize_schema
from .writes import (
    batch_status,
    keep_transcription_edits,
    refresh_batch_status,
    save_page_locked,
)

DEFAULT_DB_PATH = USER_WORK_DIR / "history.db"
_MIN_SQLITE_VERSION = (3, 35, 0)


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

    @contextmanager
    def _transaction(self, *, write: bool = False) -> Iterator[sqlite3.Connection]:
        """先取得一致的读快照或写锁。结果组装成功才提交，异常由连接上下文自动回滚。"""
        with closing(self._connect()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield conn

    def count_batches(self) -> int:
        with self._transaction() as conn:
            return queries.count_batches(conn)

    def list_batch_summaries(
        self, *, limit: int | None = None, before_id: int | None = None
    ) -> list[HistoryBatchSummary]:
        with self._transaction() as conn:
            return queries.list_batch_summaries(conn, limit=limit, before_id=before_id)

    def list_batches(self) -> list[HistoryBatch]:
        with self._transaction() as conn:
            return queries.list_batches(conn)

    def referenced_file_ids(self) -> set[str]:
        with self._transaction() as conn:
            return queries.referenced_file_ids(conn)

    def get_batch(
        self, batch_id: int, *, include_musicxml: bool = True
    ) -> HistoryBatch | None:
        with self._transaction() as conn:
            return queries.get_batch(conn, batch_id, include_musicxml=include_musicxml)

    def get_page(self, page_id: int) -> HistoryPage | None:
        with self._transaction() as conn:
            return queries.get_page(conn, page_id)

    def set_batch_display_name(self, batch_id: int, name: str | None) -> str | None:
        with self._transaction(write=True) as conn:
            return names.set_batch_display_name(conn, batch_id, name)

    def set_page_display_name(self, page_id: int, name: str | None) -> bool:
        with self._transaction(write=True) as conn:
            return names.set_page_display_name(conn, page_id, name)

    def get_manual_jianpu_batch(self, manual_jianpu_id: str) -> HistoryBatch | None:
        with self._transaction() as conn:
            return queries.get_manual_jianpu_batch(conn, manual_jianpu_id)

    def restore_page_musicxml(
        self, page_id: int, file_id: str, original: str
    ) -> HistoryPage | None:
        with self._transaction(write=True) as conn:
            return page_writes.restore_page_musicxml(conn, page_id, file_id, original)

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
        with self._transaction(write=True) as conn:
            display_name = allocate_batch_display_name(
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
                return queries.load_batch_rows(conn, row)
            batch_id = cursor.lastrowid
            if batch_id is None:
                raise RuntimeError("新建批次缺少 ID")
            page_writes.insert_pages(conn, batch_id, pages)
            status = batch_status([p.status for p in pages])
            conn.execute(
                "UPDATE history_batch SET status = ? WHERE id = ?",
                (status, batch_id),
            )
            if manual_jianpu_id is not None:
                snapshots.push_snapshot_locked(conn, batch_id, jianpu_text, "save")
            created = queries.get_batch(conn, batch_id)
            if created is None:
                raise RuntimeError("新建批次无法读回")
            return created

    def update_batch_jianpu_text(
        self, batch_id: int, jianpu_text: str, *, source: str = "save"
    ) -> HistoryBatch | None:
        with self._transaction(write=True) as conn:
            return batch_writes.update_batch_jianpu_text(
                conn, batch_id, jianpu_text, source=source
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
        with self._transaction(write=True) as conn:
            batch_row = conn.execute(
                "SELECT * FROM history_batch WHERE id = ?", (batch_id,)
            ).fetchone()
            if not batch_row:
                return None
            current_pages = batch_writes.check_save_pages(
                conn, batch_id, batch_row, pages, expected, pending_jianpu_page_ids
            )
            if source == "save":
                pending_jianpu_page_ids = keep_transcription_edits(
                    batch_row, jianpu_text, current_pages, pending_jianpu_page_ids
                )
            for page in pages:
                save_page_locked(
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
            refresh_batch_status(conn, batch_id)
            if source != "auto":
                snapshots.push_snapshot_locked(conn, batch_id, jianpu_text, source)
            return queries.get_batch(conn, batch_id)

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
        with self._transaction(write=True) as conn:
            return batch_writes.update_batch_render_state(
                conn,
                batch_id,
                render_page_file_ids,
                render_page_ocr_texts,
                render_output_stale=render_output_stale,
                render_layout_key=render_layout_key,
                render_layout_override=render_layout_override,
                load_batch=load_batch,
                expected_render_state_revision=expected_render_state_revision,
            )

    def list_snapshots(self, batch_id: int) -> list[JianpuSnapshot]:
        with self._transaction() as conn:
            return snapshots.list_snapshots(conn, batch_id)

    def update_page(self, page_id: int, patch: PageUpdate) -> HistoryPage | None:
        # 列名只取自固定的 DTO 定义。None 表示保留，空文本、空数组和 0 都要写入。
        with self._transaction(write=True) as conn:
            return page_writes.update_page(conn, page_id, patch)

    def reorder_pages(
        self,
        batch_id: int,
        jianpu_text: str,
        page_orders: list[tuple[int, str]],
    ) -> HistoryBatch | None:
        with self._transaction(write=True) as conn:
            return reorder.reorder_pages(conn, batch_id, jianpu_text, page_orders)

    def delete_batch(self, batch_id: int) -> bool:
        with self._transaction(write=True) as conn:
            cursor = conn.execute("DELETE FROM history_batch WHERE id = ?", (batch_id,))
            return cursor.rowcount > 0

    def delete_all(self) -> int:
        with self._transaction(write=True) as conn:
            cursor = conn.execute("DELETE FROM history_batch")
            return cursor.rowcount
