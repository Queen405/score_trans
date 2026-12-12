from __future__ import annotations

import json
import logging
from pathlib import Path

from ...models.common.messages import LocalizedMessage, msg
from ...models.provenance.schemas import SourceMap, SourceTextAttachment, TextAnchor
from ...services.overlay.overlay_service import find_unanchored_source_ids
from ...utils.warnings import localized_warning

logger = logging.getLogger(__name__)


def serialize_text_attachments(items: list[SourceTextAttachment]) -> str:
    if not items:
        return ""
    return json.dumps(
        [
            {
                "id": item.id,
                "text": item.text,
                "bbox": (
                    [
                        item.source_bbox.x,
                        item.source_bbox.y,
                        item.source_bbox.x + item.source_bbox.width,
                        item.source_bbox.y + item.source_bbox.height,
                    ]
                    if item.source_bbox is not None
                    else None
                ),
                "role": item.role,
                "fontSize": item.font_size,
                "confidence": item.ocr_confidence,
                "anchor": item.anchor.model_dump(),
            }
            for item in items
        ],
        ensure_ascii=False,
    )


def load_source_map(path: Path | None) -> SourceMap | None:
    if path is None:
        return None
    try:
        return SourceMap.model_validate(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError, json.JSONDecodeError):
        return None


def _log_missing(missing: dict[int, list[str]]) -> None:
    for page, source_ids in missing.items():
        if page > 0:
            localized_warning(
                logger,
                "warning.anchor",
                "第 %d 页有 %d 个原谱标记未关联到简谱文本锚点，可在原谱校正模式查看",
                page=page,
                count=len(source_ids),
            )
        else:
            localized_warning(
                logger,
                "warning.anchorUnknown",
                "有 %d 个原谱标记未关联到简谱文本锚点（来源标记缺少页码），可在原谱校正模式查看",
                count=len(source_ids),
            )


def unmapped_omr_warnings(
    source_map: SourceMap | None,
    anchors: list[TextAnchor],
) -> list[LocalizedMessage]:
    if source_map is None:
        return []

    anchored_ids = {anchor.source_id for anchor in anchors}
    missing_by_page = find_unanchored_source_ids(source_map, anchored_ids)

    _log_missing(missing_by_page)
    if not missing_by_page:
        return []
    elements_by_id = {
        element.source_id: element
        for sheet in source_map.sheets
        for element in sheet.elements
    }
    warnings: list[LocalizedMessage] = []
    for page, source_ids in missing_by_page.items():
        notehead_count = sum(
            elements_by_id.get(source_id) is not None
            and elements_by_id[source_id].shape.startswith("NOTEHEAD")
            for source_id in source_ids
        )
        if notehead_count <= 0:
            continue
        warnings.append(
            msg("warning.unmapped", page=page, count=notehead_count)
            if page > 0
            else msg("warning.unmappedSource", count=notehead_count)
        )
    return warnings
