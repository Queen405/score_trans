"""把已识别的一页转成带来源锚点的文档与渲染事件，二者共用文字附件。"""

from __future__ import annotations

from pathlib import Path

from ...domain.notation.accidentals import score_with_accidental_mode
from ...domain.sources.text_attachments import (
    apply_ocr_score_metadata,
    build_source_text_attachments,
    parse_ocr_tempo,
)
from ...domain.score.voices import preserve_voice_scores
from ...domain.write.jianpu_text import scores_to_jianpu_document
from ...models.common.messages import msg
from ...models.common.types import (
    IMAGE_SUFFIXES,
    AccidentalMode,
    PolyphonyMode,
)
from ...models.provenance.entities import JianpuDocument
from ...models.provenance.schemas import SourceMap, SourceTextAttachment
from ...models.score import JianpuScore, TextBlock
from ...models.tasks.entities import (
    ProgressCallback,
    report_progress,
)
from ...services.files.image_info import image_dimensions


def prepare_page(
    scores: list[JianpuScore],
    source: Path,
    source_map: SourceMap | None,
    *,
    part_names: list[SourceTextAttachment] | None,
    title: str | None,
    accidental_mode: AccidentalMode,
    polyphony_mode: PolyphonyMode,
    progress_callback: ProgressCallback | None,
) -> tuple[JianpuDocument, list[JianpuScore], list[SourceTextAttachment]]:
    text_attachments = (
        build_source_text_attachments(
            _visible_ocr_blocks(scores[0].text_blocks),
            scores[0],
            source_map,
            image_size=_source_image_size(source),
        )
        if scores
        else []
    )
    if part_names is not None:
        text_attachments.extend(part_names)
        apply_ocr_score_metadata(scores, text_attachments)
    for score in scores:
        score.title = title or score.title
    report_progress(progress_callback, "convert", 72, msg("progress.draft"))
    document = scores_to_jianpu_document(
        scores,
        accidental_mode=accidental_mode,
        polyphony_mode=polyphony_mode,
    )
    render_scores = [
        score_with_accidental_mode(score, accidental_mode=accidental_mode)
        for score in (
            preserve_voice_scores(scores) if polyphony_mode == "preserve" else scores
        )
    ]
    return document, render_scores, text_attachments


def _visible_ocr_blocks(blocks: list[TextBlock]) -> list[TextBlock]:
    return [
        block
        for block in blocks
        if block.text.strip()
        and block.role != "measure_number"
        and (
            block.bbox is not None
            or block.confidence is not None
            or block.role == "title"
            or (
                block.role in {"expression", "other"}
                and parse_ocr_tempo(block.text) is not None
            )
        )
    ]


def _source_image_size(path: Path) -> tuple[int, int] | None:
    if path.suffix.lower() not in IMAGE_SUFFIXES:
        return None
    try:
        width, height = image_dimensions(path)
    except OSError:
        return None
    return int(width), int(height)
