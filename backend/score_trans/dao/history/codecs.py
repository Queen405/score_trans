"""历史记录中布局、OCR、锚点与文件引用的 JSON 编解码。"""

from __future__ import annotations

import json
import sqlite3

from ...models.common.messages import LocalizedMessage, original, technical
from ...models.history.entities import (
    HistoryRenderPageOcrText,
)
from ...models.provenance.schemas import SourceTextAttachment, TextAnchor
from ...models.render.layout import A4LayoutRequest
from ..layout_scale import SCALE_VERSION, upgraded_scale_fields


def dump_render_layout_override(layout: A4LayoutRequest | None) -> str | None:
    if layout is None:
        return None
    return json.dumps(
        {**layout.model_dump(mode="json"), SCALE_VERSION: 1}, ensure_ascii=False
    )


def load_render_layout_override(payload: str | None) -> A4LayoutRequest | None:
    if not payload:
        return None
    fields = json.loads(payload)
    if isinstance(fields, dict) and SCALE_VERSION not in fields:
        fields.update(upgraded_scale_fields(fields))
    return A4LayoutRequest.model_validate(fields)


def dump_string_list(items: list[str]) -> str:
    return json.dumps([item for item in items if item], ensure_ascii=False)


def load_string_list(payload: str) -> list[str]:
    try:
        raw = json.loads(payload or "[]")
    except json.JSONDecodeError:
        return []
    if not isinstance(raw, list):
        return []
    return [str(item) for item in raw if str(item)]


def dump_string_dict(items: dict[str, str]) -> str:
    return json.dumps(items, ensure_ascii=False, separators=(",", ":"))


def load_string_dict(payload: str) -> dict[str, str]:
    try:
        raw = json.loads(payload or "{}")
    except json.JSONDecodeError:
        return {}
    if not isinstance(raw, dict):
        return {}
    return {
        str(key): str(value) for key, value in raw.items() if isinstance(value, str)
    }


def dump_render_page_ocr_texts(items: list[HistoryRenderPageOcrText]) -> str:
    return json.dumps(
        [
            {"page_index": int(item.page_index), "ocr_text": item.ocr_text}
            for item in items
            if item.page_index >= 0
        ],
        ensure_ascii=False,
    )


def load_render_page_ocr_texts(payload: str) -> list[HistoryRenderPageOcrText]:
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


def dump_text_anchors(items: list[TextAnchor]) -> str:
    return json.dumps(
        [item.model_dump() for item in items],
        ensure_ascii=False,
        separators=(",", ":"),
    )


def load_text_anchors(payload: str) -> list[TextAnchor]:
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


def dump_text_attachments(items: list[SourceTextAttachment]) -> str:
    return json.dumps(
        [item.model_dump() for item in items],
        ensure_ascii=False,
        separators=(",", ":"),
    )


def load_text_attachments(payload: str) -> list[SourceTextAttachment]:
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
