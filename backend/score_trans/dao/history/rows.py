"""将当前库结构的一批行还原成历史对象。仅轻量查询省略两列 MusicXML。"""

from __future__ import annotations

import json
import sqlite3

from ...models.convert.schemas import MusicXmlNotationOptions
from ...models.history.entities import (
    HistoryBatch,
    HistoryPage,
)
from ..layout_scale import restored_layout_key
from .codecs import (
    _load_issues,
    load_render_layout_override,
    load_render_page_ocr_texts,
    load_string_dict,
    load_string_list,
    load_text_anchors,
    load_text_attachments,
)


def row_to_batch_rows(
    row: sqlite3.Row,
    page_rows: list[sqlite3.Row],
) -> HistoryBatch:
    batch = HistoryBatch(
        id=row["id"],
        display_name=row["display_name"],
        created_at=row["created_at"],
        page_count=row["page_count"],
        status=row["status"],
        jianpu_text=row["jianpu_text"],
        manual_jianpu_id=row["manual_jianpu_id"],
        render_page_file_ids=load_string_list(row["render_page_file_ids"]),
        render_page_ocr_texts=load_render_page_ocr_texts(row["render_page_ocr_texts"]),
        render_output_stale=bool(row["render_output_stale"]),
        engine_version=(row["engine_version"]),
        render_layout_key=restored_layout_key(row["render_layout_key"]),
        render_layout_override=load_render_layout_override(
            row["render_layout_override"]
        ),
        document_revision=(row["document_revision"]),
    )
    batch.pages = [row_to_page(pr) for pr in page_rows]
    pending_ids = set(json.loads(row["pending_jianpu_page_ids"]))
    batch.pending_jianpu_page_ids = [
        page.id for page in batch.pages if page.id in pending_ids
    ]
    return batch


def row_to_page(row: sqlite3.Row) -> HistoryPage:
    return HistoryPage(
        id=row["id"],
        batch_id=row["batch_id"],
        display_name=row["display_name"],
        input_file_name=row["input_file_name"],
        input_file_id=row["input_file_id"],
        source_document_file_id=(row["source_document_file_id"]),
        source_document_name=(row["source_document_name"]),
        source_page_index=(row["source_page_index"]),
        source_rotation=(row["source_rotation"]),
        task_id=row["task_id"],
        musicxml_file_id=row["musicxml_file_id"],
        notation_options=(
            MusicXmlNotationOptions.model_validate_json(row["notation_options"])
            if row["notation_options"]
            else None
        ),
        jianpu_text=row["jianpu_text"],
        ocr_text=row["ocr_text"],
        text_attachments=load_text_attachments(row["text_attachments"]),
        svg_file_id=row["svg_file_id"],
        engine_version=(row["engine_version"]),
        document_revision=(row["document_revision"]),
        overlay_svg_file_id=row["overlay_svg_file_id"],
        overlay_file_id=(row["overlay_file_id"]),
        source_map_file_id=(row["source_map_file_id"]),
        text_hash=row["text_hash"],
        text_anchors=load_text_anchors(row["text_anchors"]),
        text_anchor_baseline_text=(row["text_anchor_baseline_text"]),
        text_anchor_baseline_anchors=load_text_anchors(
            row["text_anchor_baseline_anchors"]
        ),
        status=row["status"],
        error_message=_load_issues(row),
        completed_at=row["completed_at"],
        position=row["position"],
        omr_file_id=row["omr_file_id"],
        original_musicxml=(
            row["original_musicxml"] if "original_musicxml" in row.keys() else ""
        ),
        working_musicxml=(
            row["working_musicxml"] if "working_musicxml" in row.keys() else ""
        ),
        deleted_source_ids=load_string_list(row["deleted_source_ids"]),
        recognition_candidate_selections=load_string_dict(
            row["recognition_candidate_selections"]
        ),
    )
