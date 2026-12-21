from __future__ import annotations
from .source_ids import _score_source_ids
from .tempo_text import (
    parse_ocr_tempo as parse_ocr_tempo,
    _located_tempos,
    _apply_tempos,
)
from .semantic_text import _semantic_texts, _duplicates_semantic_text


from ...models.provenance.schemas import (
    BoundingBox,
    SourceElement,
    SourceMap,
    SourceTextAttachment,
    TextPlacementAnchor,
)
from ...models.score import DocumentState, JianpuScore, TextBlock
from ..score.part_names import apply_part_names


def apply_ocr_score_metadata(
    scores: list[JianpuScore],
    attachments: list[SourceTextAttachment],
    *,
    document_state: DocumentState | None = None,
) -> None:
    """Supplement missing score metadata from the OCR text on this page."""
    if not scores or not attachments:
        return
    apply_part_names(scores, attachments)
    _ocr_title(scores, attachments)

    parts = [score for score in scores if score.measures]
    if not parts:
        return
    positioned: dict[int, set[int]] = {}
    for _, index, tempo in _located_tempos(parts, attachments):
        positioned.setdefault(index, set()).add(tempo)
    if not positioned:
        return

    active = _apply_tempos(parts, positioned)
    if document_state is not None and active is not None:
        document_state.tempo = active
        document_state.tempo_explicit = True


def duplicate_ocr_tempo_ids(
    scores: list[JianpuScore],
    attachments: list[SourceTextAttachment],
    *,
    source_prefix: str = "",
) -> set[str]:
    """Find OCR marks already represented by the corresponding score tempo."""
    return {
        item.id
        for item, index, tempo in _located_tempos(scores, attachments, source_prefix)
        if any(
            index < len(score.measures) and score.measures[index].tempo == tempo
            for score in scores
        )
    }


def build_source_text_attachments(
    blocks: list[TextBlock],
    score: JianpuScore,
    source_map: SourceMap | None,
    *,
    image_size: tuple[int, int] | None = None,
) -> list[SourceTextAttachment]:
    """Convert OCR output into stable source-space text attachments."""
    width, height, candidates = _source_geometry(source_map, image_size, score)
    semantic = _semantic_texts(score)
    attachments: list[SourceTextAttachment] = []
    for index, block in enumerate(blocks):
        text = block.text.strip()
        if (
            not text
            or block.role == "measure_number"
            or _duplicates_semantic_text(block, semantic)
        ):
            continue
        bbox = _source_bbox(block.bbox)
        anchor = _anchor_for_block(block, bbox, candidates, width, height)
        attachments.append(
            SourceTextAttachment(
                id=f"ocr-{index}",
                text=text,
                role=block.role,
                source_bbox=bbox,
                font_size=block.font_size,
                ocr_confidence=block.confidence,
                anchor=anchor,
            )
        )
    return attachments


def _anchor_for_block(
    block: TextBlock,
    bbox: BoundingBox | None,
    candidates: list[SourceElement],
    width: int,
    height: int,
) -> TextPlacementAnchor:
    relative_y = _relative_y(bbox, height)
    if block.role in {"title", "instrument"}:
        return TextPlacementAnchor(kind="score_start", relative_y=relative_y)
    if block.role == "footer":
        return TextPlacementAnchor(kind="score_end", relative_y=relative_y)
    if bbox is None or not candidates or width <= 0 or height <= 0:
        return TextPlacementAnchor(
            kind="source_relative",
            relative_y=relative_y if relative_y is not None else 0.5,
        )

    candidate, distance = min(
        (
            (
                element,
                _element_distance(block.role, bbox, element, width, height),
            )
            for element in candidates
        ),
        key=lambda item: item[1],
    )
    return TextPlacementAnchor(
        kind="source_element",
        source_id=candidate.source_id,
        relative_y=relative_y,
        mapping_confidence=max(0.0, min(1.0, 1.0 - distance / 3.0)),
    )


def _element_distance(
    role: str,
    block: BoundingBox,
    element: SourceElement,
    width: int,
    height: int,
) -> float:
    block_cx = block.x + block.width / 2
    block_cy = block.y + block.height / 2
    bounds = element.bounds
    element_cx = bounds.x + bounds.width / 2
    element_cy = bounds.y + bounds.height / 2
    horizontal_gap = max(0.0, abs(element_cx - block_cx) - block.width / 2) / width
    vertical_gap = abs(element_cy - block_cy) / height
    direction_penalty = 0.0
    if role == "lyric" and element_cy > block_cy:
        direction_penalty = 1.0
    elif role == "expression" and element_cy < block_cy:
        direction_penalty = 0.5
    return horizontal_gap + vertical_gap * 3.0 + direction_penalty


def _source_bbox(
    bbox: tuple[float, float, float, float] | None,
) -> BoundingBox | None:
    if bbox is None:
        return None
    x1, y1, x2, y2 = bbox
    if x2 <= x1 or y2 <= y1:
        return None
    return BoundingBox(x=x1, y=y1, width=x2 - x1, height=y2 - y1)


def _relative_y(bbox: BoundingBox | None, height: int) -> float | None:
    if bbox is None or height <= 0:
        return None
    center = (bbox.y + bbox.height / 2) / height
    return max(0.0, min(1.0, center))


def _ocr_title(
    scores: list[JianpuScore], attachments: list[SourceTextAttachment]
) -> None:
    if not scores[0].title:
        for item in attachments:
            if item.role == "title" and item.text.strip():
                scores[0].title = " ".join(item.text.split())
                break


def _source_geometry(
    source_map: SourceMap | None, image_size: tuple[int, int] | None, score: JianpuScore
) -> tuple[int, int, list[SourceElement]]:
    sheet = source_map.sheets[0] if source_map and source_map.sheets else None
    width, height = image_size or (
        (sheet.width, sheet.height) if sheet is not None else (0, 0)
    )
    source_ids = _score_source_ids(score)
    candidates = (
        [
            element
            for element in sheet.elements
            if element.source_id in source_ids
            or element.musicxml_locator.contains.startswith("n-")
        ]
        if sheet is not None
        else []
    )
    return width, height, candidates
