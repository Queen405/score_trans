"""将自动定位的文字附件和用户手工放置的文字合成一页。"""

from __future__ import annotations

import json

from ...domain.text_attachments import duplicate_ocr_tempo_ids
from ...models.provenance.schemas import (
    RenderedTextBlock,
    SourceTextAttachment,
)
from ...models.render.schemas import (
    BatchRenderPageRequest,
    BatchRenderRequest,
    RenderPageMeasureRange,
)
from ...models.score import JianpuScore, TextBlock
from .source_ranges import _request_source_page_index, _source_page_for_index


def _parse_ocr_text(payload: str) -> list[TextBlock]:
    try:
        raw = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise ValueError(f"OCR 数据不是有效 JSON：{exc.msg}") from exc
    if not isinstance(raw, list):
        raise ValueError("OCR 数据必须是数组")

    blocks: list[TextBlock] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text") or "").strip()
        if not text:
            continue
        bbox_raw = item.get("bbox")
        bbox = None
        if isinstance(bbox_raw, list | tuple) and len(bbox_raw) == 4:
            try:
                bbox = tuple(float(v) for v in bbox_raw)
            except (TypeError, ValueError):
                bbox = None
        role = item.get("role") or "other"
        if role not in {
            "title",
            "instrument",
            "lyric",
            "expression",
            "footer",
            "measure_number",
            "other",
        }:
            role = "other"
        font_size = item.get("fontSize", item.get("font_size"))
        try:
            font_size = float(font_size) if font_size is not None else None
        except (TypeError, ValueError):
            font_size = None
        blocks.append(TextBlock(text=text, bbox=bbox, role=role, font_size=font_size))
    return blocks


def _serialize_ocr_text(blocks: list[TextBlock], *, id_prefix: str = "ocr") -> str:
    return json.dumps(
        [
            {
                "id": f"{id_prefix}-{index}",
                "text": block.text,
                "bbox": list(block.bbox) if block.bbox is not None else None,
                "role": block.role,
                "fontSize": block.font_size,
            }
            for index, block in enumerate(blocks)
            if block.text.strip()
        ],
        ensure_ascii=False,
    )


def _aligned_source_attachments(
    pages: list[BatchRenderPageRequest],
    scores: list[JianpuScore],
    *,
    only_source_page_index: int | None = None,
    native_title: str | None = None,
) -> list[list[SourceTextAttachment]]:
    indexed_pages = [
        (_request_source_page_index(page, index), page)
        for index, page in enumerate(pages)
    ]
    if only_source_page_index is not None:
        indexed_pages = [
            (source_index, page)
            for source_index, page in indexed_pages
            if source_index == only_source_page_index
        ]
    max_index = max((source_index for source_index, _ in indexed_pages), default=-1)
    aligned: list[list[SourceTextAttachment]] = [[] for _ in range(max_index + 1)]
    scores_by_source: dict[int, list[JianpuScore]] = {}
    for score in scores:
        if (
            score.measures
            and (source_index := score.measures[0].source_page_index) is not None
        ):
            scores_by_source.setdefault(source_index, []).append(score)
    for source_index, page in indexed_pages:
        duplicate_tempos = duplicate_ocr_tempo_ids(
            scores_by_source.get(source_index, []),
            page.text_attachments,
            source_prefix=f"p{source_index}|",
        )
        aligned[source_index].extend(
            item
            for item in page.text_attachments
            if item.id not in duplicate_tempos
            and not (
                native_title
                and item.role == "title"
                and item.text.split() == native_title.split()
            )
        )
    return aligned


def _resolved_render_page_ocr_texts(
    req: BatchRenderRequest,
    measure_ranges_by_page: list[list[RenderPageMeasureRange]],
    *,
    page_offset: int = 0,
    source_page_indices: list[int] | None = None,
) -> dict[int, str]:
    suggested = _suggested_render_page_ocr_texts(
        req,
        measure_ranges_by_page,
        source_page_indices=source_page_indices,
    )
    has_structured_attachments = any(
        page.text_attachments for page in (req.source_pages or req.pages)
    )
    saved = {
        item.page_index: (
            _manual_render_page_ocr_text(item.ocr_text)
            if has_structured_attachments
            else item.ocr_text
        )
        for item in req.render_page_ocr_texts
        if item.page_index >= 0
    }
    saved = {page_index: payload for page_index, payload in saved.items() if payload}
    resolved: dict[int, str] = {}
    for local_index in range(len(measure_ranges_by_page)):
        global_index = page_offset + local_index
        resolved[local_index] = saved.get(global_index, suggested.get(local_index, ""))
    if page_offset == 0 and source_page_indices is None:
        for page_index, ocr_text in saved.items():
            if page_index not in resolved:
                resolved[page_index] = ocr_text
    return resolved


def _suggested_render_page_ocr_texts(
    req: BatchRenderRequest,
    measure_ranges_by_page: list[list[RenderPageMeasureRange]],
    *,
    source_page_indices: list[int] | None = None,
) -> dict[int, str]:
    source_pages = req.source_pages or req.pages
    if source_page_indices is None:
        source_page_indices = list(range(len(source_pages)))
    blocks_by_page: dict[int, list[TextBlock]] = {}
    for source_index in source_page_indices:
        source_page = _source_page_for_index(source_pages, source_index)
        if source_page is None:
            continue
        if source_page.text_attachments or not source_page.ocr_text:
            continue
        target_page_index = _first_render_page_for_source(
            measure_ranges_by_page,
            source_index,
        )
        if target_page_index is None:
            target_page_index = min(
                source_index, max(0, len(measure_ranges_by_page) - 1)
            )
        source_blocks = _parse_ocr_text_lenient(source_page.ocr_text)
        placed_blocks = _place_blocks_in_a4_safe_area(source_blocks)
        if placed_blocks:
            blocks_by_page.setdefault(target_page_index, []).extend(placed_blocks)
    return {
        page_index: _serialize_ocr_text(blocks, id_prefix=f"a4p{page_index}")
        for page_index, blocks in blocks_by_page.items()
    }


def _first_render_page_for_source(
    measure_ranges_by_page: list[list[RenderPageMeasureRange]],
    source_page_index: int,
) -> int | None:
    for page_index, ranges in enumerate(measure_ranges_by_page):
        if any(item.source_page_index == source_page_index for item in ranges):
            return page_index
    return None


def _parse_ocr_text_lenient(payload: str) -> list[TextBlock]:
    try:
        return _parse_ocr_text(payload)
    except ValueError:
        return []


def combine_page_text(
    manual: dict[int, str],
    rendered: dict[int, list[RenderedTextBlock]],
    page_count: int,
) -> dict[int, str]:
    result: dict[int, str] = {}
    for page_index in range(page_count):
        manual_items = _page_items(manual.get(page_index, ""))
        rendered_items = [
            {
                "id": block.id,
                "text": block.text,
                "bbox": [
                    block.bbox.x,
                    block.bbox.y,
                    block.bbox.x + block.bbox.width,
                    block.bbox.y + block.bbox.height,
                ],
                "role": block.role,
                "fontSize": block.font_size,
                "sourcePageIndex": block.source_page_index,
                "sourceAttachmentId": block.source_attachment_id,
                "anchor": block.anchor.model_dump(),
            }
            for block in rendered.get(page_index, [])
        ]
        items = [*manual_items, *rendered_items]
        result[page_index] = json.dumps(items, ensure_ascii=False) if items else ""
    return result


def _page_items(payload: str) -> list[dict[str, object]]:
    if not payload.strip():
        return []
    try:
        raw = json.loads(payload)
    except json.JSONDecodeError:
        return []
    if not isinstance(raw, list):
        return []
    return [item for item in raw if isinstance(item, dict)]


def _manual_render_page_ocr_text(payload: str) -> str:
    items = [
        item for item in _page_items(payload) if not item.get("sourceAttachmentId")
    ]
    return json.dumps(items, ensure_ascii=False) if items else ""


def _place_blocks_in_a4_safe_area(blocks: list[TextBlock]) -> list[TextBlock]:
    placed: list[TextBlock] = []
    for block in blocks:
        text = block.text.strip()
        if not text or block.role == "measure_number":
            continue
        font_size = _safe_font_size(block.font_size)
        y1 = 120.0 + len(placed) * 30.0
        if y1 > 1754 - 84:
            break
        width = _safe_block_width(block, font_size)
        placed.append(
            TextBlock(
                text=text,
                bbox=(84.0, y1, 84.0 + width, y1 + font_size * 1.35),
                role=block.role,
                font_size=font_size,
            )
        )
    return placed


def _safe_font_size(value: float | None) -> float:
    if value is None:
        return 20.0
    return max(8.0, min(48.0, float(value)))


def _safe_block_width(block: TextBlock, font_size: float) -> float:
    if block.bbox is not None:
        raw_width = abs(block.bbox[2] - block.bbox[0])
    else:
        raw_width = len(block.text.strip()) * font_size * 0.8
    return max(80.0, min(1240 - 84 * 2, raw_width or 80.0))
