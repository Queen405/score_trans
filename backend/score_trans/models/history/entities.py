from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Literal

from ..common.messages import LocalizedMessage
from ..convert.schemas import MusicXmlNotationOptions
from ..provenance.schemas import SourceTextAttachment, TextAnchor
from ..render.layout import PUBLICATION_ENGINE_VERSION, A4LayoutRequest


def working_musicxml_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(slots=True)
class HistoryPage:
    id: int = 0
    batch_id: int = 0
    input_file_name: str = ""
    input_file_id: str = ""
    source_document_file_id: str = ""
    source_document_name: str = ""
    source_page_index: int = -1
    source_rotation: int = 0
    task_id: str = ""
    musicxml_file_id: str = ""
    notation_options: MusicXmlNotationOptions | None = None
    jianpu_text: str = ""
    ocr_text: str = ""
    text_attachments: list[SourceTextAttachment] = field(default_factory=list)
    svg_file_id: str = ""
    engine_version: str = PUBLICATION_ENGINE_VERSION
    document_revision: str = ""
    overlay_svg_file_id: str = ""
    overlay_file_id: str = ""
    source_map_file_id: str = ""
    text_hash: str = ""
    text_anchors: list[TextAnchor] = field(default_factory=list)
    text_anchor_baseline_text: str = ""
    text_anchor_baseline_anchors: list[TextAnchor] = field(default_factory=list)
    status: str = "completed"
    error_message: list[LocalizedMessage] = field(default_factory=list)
    completed_at: str = ""
    position: int = 0
    omr_file_id: str = ""
    original_musicxml: str = ""
    working_musicxml: str = ""
    deleted_source_ids: list[str] = field(default_factory=list)
    recognition_candidate_selections: dict[str, str] = field(default_factory=dict)
    display_name: str | None = None


@dataclass(slots=True)
class HistoryRenderPageOcrText:
    page_index: int = 0
    ocr_text: str = ""


@dataclass(slots=True)
class HistoryBatch:
    id: int = 0
    created_at: str = ""
    page_count: int = 0
    status: str = "completed"
    jianpu_text: str = ""
    manual_jianpu_id: str | None = None
    pending_jianpu_page_ids: list[int] = field(default_factory=list)
    render_page_file_ids: list[str] = field(default_factory=list)
    engine_version: str = PUBLICATION_ENGINE_VERSION
    render_layout_key: str = ""
    render_layout_override: A4LayoutRequest | None = None
    document_revision: str = ""
    render_page_ocr_texts: list[HistoryRenderPageOcrText] = field(default_factory=list)
    render_output_stale: bool = False
    pages: list[HistoryPage] = field(default_factory=list)
    display_name: str | None = None

    def render_state_revision(self) -> str:
        snapshot = (
            self.jianpu_text,
            self.pending_jianpu_page_ids,
            [
                (
                    p.id,
                    p.task_id,
                    p.status,
                    p.jianpu_text,
                    p.text_hash,
                    p.musicxml_file_id,
                    p.source_rotation,
                    p.document_revision,
                    p.ocr_text,
                    p.input_file_id,
                    p.source_document_file_id,
                    p.source_page_index,
                    p.source_map_file_id,
                    [
                        attachment.model_dump(mode="json")
                        for attachment in p.text_attachments
                    ],
                    p.notation_options.model_dump(mode="json")
                    if p.notation_options
                    else None,
                )
                for p in self.pages
            ],
            self.engine_version,
            self.render_page_file_ids,
            [(item.page_index, item.ocr_text) for item in self.render_page_ocr_texts],
            self.render_layout_key,
            self.render_layout_override.model_dump(mode="json")
            if self.render_layout_override
            else None,
            self.render_output_stale,
        )
        return hashlib.sha256(
            json.dumps(snapshot, sort_keys=True).encode("utf-8")
        ).hexdigest()


HistorySourceType = Literal["image", "xml", "pdf", "jianpu"]


@dataclass(slots=True)
class HistoryBatchSummary:
    id: int = 0
    created_at: str = ""
    page_count: int = 0
    status: str = "completed"
    first_file_name: str = ""
    last_completed_at: str = ""
    source_types: list[HistorySourceType] = field(default_factory=list)
    display_name: str | None = None


@dataclass(slots=True)
class JianpuSnapshot:
    id: int = 0
    batch_id: int = 0
    jianpu_text: str = ""
    source: str = "save"
    created_at: str = ""
