"""批次写入只接收上层已经加锁的连接。小节文本、来源锚点和快照必须一同提交或回滚。"""

from __future__ import annotations

import json
import sqlite3

from ...models.history.entities import (
    HistoryPage,
    working_musicxml_sha256,
)
from ...models.history.schemas import PageUpdate
from ...models.render.layout import PUBLICATION_ENGINE_VERSION
from ...utils.jianpu_pages import pages_with_jianpu_body
from .codecs import (
    dump_string_dict,
    dump_string_list,
    dump_text_anchors,
    dump_text_attachments,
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


def save_page_locked(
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
            deleted_source_ids = ?, recognition_candidate_selections = ?, engine_version = ?
        WHERE id = ?
        """,
        (
            page.task_id,
            page.musicxml_file_id,
            page.notation_options.model_dump_json() if page.notation_options else None,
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
            PUBLICATION_ENGINE_VERSION if page.svg_file_id else "",
            page.id,
        ),
    )


def refresh_batch_status(conn: sqlite3.Connection, batch_id: int) -> None:
    rows = conn.execute(
        "SELECT status FROM history_page WHERE batch_id = ?", (batch_id,)
    ).fetchall()
    status = batch_status([row["status"] for row in rows])
    conn.execute(
        "UPDATE history_batch SET status = ?, page_count = ? WHERE id = ?",
        (status, len(rows), batch_id),
    )


def page_save_version(row: sqlite3.Row) -> dict[str, object]:
    version = dict(row)
    version["working_musicxml_sha256"] = working_musicxml_sha256(
        version.pop("working_musicxml") or ""
    )
    return version


def keep_transcription_edits(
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


def batch_status(statuses: list[str]) -> str:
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


def page_updates(patch: PageUpdate) -> dict[str, str | int]:
    """同一次更新写入正文、附件和渲染版本。JSON 列使用与批次保存相同的编码。"""
    columns: dict[str, str | int] = {}
    for name in PageUpdate.model_fields:
        value = getattr(patch, name)
        if value is None:
            continue
        if name in {"text_anchors", "text_anchor_baseline_anchors"}:
            value = dump_text_anchors(value)
        elif name == "text_attachments":
            value = dump_text_attachments(value)
        elif name == "deleted_source_ids":
            value = dump_string_list(value)
        elif name == "recognition_candidate_selections":
            value = dump_string_dict(value)
        columns[name] = value
    if patch.svg_file_id is not None:
        columns["engine_version"] = PUBLICATION_ENGINE_VERSION
    return columns
