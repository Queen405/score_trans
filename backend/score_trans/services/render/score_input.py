"""按输入类型准备分谱，保留演奏记号的来源锚点。"""

from __future__ import annotations

from pathlib import Path

from ...domain.accidentals import score_with_accidental_mode
from ...domain.jianpu import (
    normalize_jianpu_text,
)
from ...domain.measure_counts import find_measure_count_mismatch
from ...domain.parse.jianpu_text import parse_jianpu_parts
from ...domain.provenance import apply_text_anchors_to_parts
from ...models.common.errors import (
    JianpuMeasureCountError,
    JianpuValidationError,
)
from ...models.common.types import (
    AccidentalMode,
    InstrumentProfile,
    MeasureNumberMode,
)
from ...models.provenance.schemas import (
    TextAnchor,
)
from ...models.score import DocumentState, JianpuScore
from ...services.jianpu.conversion import MusicXmlConverter
from ...services.render import RenderedA4FilePage
from ...services.render.options import A4LayoutOptions
from ...services.render.render_service import PublicationRenderService


def _effective_title(
    request_title: str | None, scores: list[JianpuScore]
) -> str | None:
    """Resolve the render title: explicit request title first, parsed score title next.

    A ``None`` result means the score genuinely carries no title, and callers
    render it without one. No language-specific default lives here: the client
    owns the fallback title and supplies it through the request payload.
    """
    if request_title:
        return request_title
    if scores and scores[0].title:
        return scores[0].title
    return None


def _validate_multi_part_measure_counts(scores: list[JianpuScore]) -> None:
    mismatch = find_measure_count_mismatch(scores)
    if mismatch is None:
        return
    raise JianpuMeasureCountError(mismatch[1])


class XmlPublication:
    def __init__(
        self,
        converter: MusicXmlConverter | None = None,
        render_service: PublicationRenderService | None = None,
    ) -> None:
        self.converter = converter or MusicXmlConverter()
        self.render_service = render_service or PublicationRenderService()

    def execute_page(
        self,
        musicxml_path: str | Path,
        output_path: str | Path,
        *,
        page_width: float,
        page_height: float,
        target_key: str = "C",
        accidental_mode: AccidentalMode = "auto",
        instrument_profile: InstrumentProfile | None = None,
        show_measure_numbers: bool = True,
        measure_number_mode: MeasureNumberMode = "all",
        initial_measure_number: int = 1,
        title: str | None = None,
    ) -> Path:
        scores = self.build_scores(
            musicxml_path,
            target_key=target_key,
            accidental_mode=accidental_mode,
            instrument_profile=instrument_profile,
            title=title,
        )
        _validate_multi_part_measure_counts(scores)
        first_score = scores[0] if scores else JianpuScore()
        return self.render_service.render_scores_page_svg(
            scores,
            output_path,
            page_width=page_width,
            page_height=page_height,
            title=title or first_score.title,
            show_measure_numbers=show_measure_numbers,
            measure_number_mode=measure_number_mode,
            initial_measure_number=initial_measure_number,
        )

    def execute_a4_pages(
        self,
        musicxml_path: str | Path,
        output_path: str | Path,
        *,
        target_key: str = "C",
        accidental_mode: AccidentalMode = "auto",
        instrument_profile: InstrumentProfile | None = None,
        show_measure_numbers: bool = True,
        measure_number_mode: MeasureNumberMode = "all",
        initial_measure_number: int = 1,
        title: str | None = None,
        content_scale_percent: int = 67,
        system_gap_percent: int = 92,
        short_note_gap_percent: int = 90,
        beat_gap_percent: int = 100,
        break_beams_at_beat: bool = False,
        layout: A4LayoutOptions | None = None,
    ) -> list[RenderedA4FilePage]:
        scores = self.build_scores(
            musicxml_path,
            target_key=target_key,
            accidental_mode=accidental_mode,
            instrument_profile=instrument_profile,
            title=title,
        )
        _validate_multi_part_measure_counts(scores)
        first_score = scores[0] if scores else JianpuScore()
        return self.render_service.render_scores_a4_svg_pages(
            scores,
            output_path,
            title=title or first_score.title,
            show_measure_numbers=show_measure_numbers,
            measure_number_mode=measure_number_mode,
            initial_measure_number=initial_measure_number,
            content_scale_percent=content_scale_percent,
            system_gap_percent=system_gap_percent,
            short_note_gap_percent=short_note_gap_percent,
            beat_gap_percent=beat_gap_percent,
            break_beams_at_beat=break_beams_at_beat,
            layout=layout,
        )

    def build_scores(
        self,
        musicxml_path: str | Path,
        *,
        target_key: str = "C",
        accidental_mode: AccidentalMode = "auto",
        instrument_profile: InstrumentProfile | None = None,
        title: str | None = None,
        document_state: DocumentState | None = None,
    ) -> list[JianpuScore]:
        scores = self.converter.build_scores(
            musicxml_path,
            target_key=target_key,
            instrument_profile=instrument_profile,
            document_state=document_state,
        )
        if title:
            for score in scores:
                score.title = title
        return [
            score_with_accidental_mode(score, accidental_mode=accidental_mode)
            for score in scores
        ]


class TextPublication:
    def __init__(self, render_service: PublicationRenderService | None = None) -> None:
        self.render_service = render_service or PublicationRenderService()

    def execute_a4_pages(
        self,
        input_path: str | Path,
        output_path: str | Path,
        *,
        title: str | None = None,
        show_measure_numbers: bool = True,
        measure_number_mode: MeasureNumberMode = "all",
        initial_measure_number: int = 1,
        text_anchors: list[TextAnchor] | None = None,
        content_scale_percent: int = 67,
        system_gap_percent: int = 92,
        short_note_gap_percent: int = 90,
        beat_gap_percent: int = 100,
        break_beams_at_beat: bool = False,
        layout: A4LayoutOptions | None = None,
    ) -> list[RenderedA4FilePage]:
        text = Path(input_path).read_text(encoding="utf-8")
        parts = parse_jianpu_parts(text, title=title, recover=True)
        scores = [part.score for part in parts]
        _validate_multi_part_measure_counts(scores)
        if text_anchors:
            apply_text_anchors_to_parts(parts, text_anchors)
        return self.render_service.render_scores_a4_svg_pages(
            scores,
            output_path,
            title=_effective_title(title, scores),
            show_measure_numbers=show_measure_numbers,
            measure_number_mode=measure_number_mode,
            initial_measure_number=initial_measure_number,
            content_scale_percent=content_scale_percent,
            system_gap_percent=system_gap_percent,
            short_note_gap_percent=short_note_gap_percent,
            beat_gap_percent=beat_gap_percent,
            break_beams_at_beat=break_beams_at_beat,
            layout=layout,
        )


def prepare_text(text: str, title: str | None, *, preview: bool) -> str:
    """正式规范化报出语法错误，交互预览保留错误所在的原文供定位。"""
    try:
        return normalize_jianpu_text(text, title=title)
    except JianpuValidationError:
        if not preview:
            raise
        return text
