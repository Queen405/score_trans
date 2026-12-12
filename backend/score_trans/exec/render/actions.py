from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from pathlib import Path

from ...domain.accidentals import score_with_accidental_mode
from ...domain.jianpu import (
    normalize_jianpu_text,
)
from ...domain.measure_counts import find_measure_count_mismatch
from ...domain.parse.jianpu_text import parse_jianpu_parts
from ...domain.playback_timeline import score_parts
from ...domain.provenance import apply_text_anchors_to_parts
from ...domain.text_attachments import duplicate_ocr_tempo_ids
from ...domain.text_placement import place_source_text_attachments
from ...models.common.errors import (
    CodedValidationError,
    JianpuMeasureCountError,
    JianpuValidationError,
    MissingFileError,
    RenderError,
)
from ...models.common.types import (
    AccidentalMode,
    InstrumentProfile,
    MeasureNumberMode,
)
from ...models.provenance.schemas import (
    RenderedTextBlock,
    SourceTextAttachment,
    TextAnchor,
)
from ...models.render.navigation import PageNavigation, PageNavigationRequest
from ...models.render.schemas import (
    BatchMeasurePreviewRequest,
    BatchMeasurePreviewResponse,
    BatchRenderPageRequest,
    BatchRenderRequest,
    BatchRenderResponse,
    FinalRenderRequest,
    FinalRenderResponse,
    LiveJianpuSvgRequest,
    LiveJianpuSvgResponse,
    MeasureEditBox,
    MeasureEditIndexRequest,
    MeasureEditIndexResponse,
    NormalizeJianpuTextRequest,
    NormalizeJianpuTextResponse,
    PreservingLayoutRequest,
    PreservingLayoutResponse,
    RenderedSvgPage,
    RenderJianpuSvgRequest,
    RenderJianpuSvgResponse,
    RenderJianpuTextSvgRequest,
    RenderJianpuTextSvgResponse,
    RenderPageMeasureBox,
    RenderPageMeasureRange,
)
from ...models.score import DocumentState, JianpuScore, TextBlock
from ...models.syntax.schemas import diagnostic_text
from ...services.files.image_info import image_dimensions
from ...services.files.upload_service import UploadService
from ...services.ocr.providers import create_configured_ocr_provider
from ...services.render import A4MeasureRange, RenderedA4FilePage
from ...services.render.main import (
    PublicationPage,
    project_a4_publication_pages,
    render_jianpu_svg,
    render_live_measure_preview,
)
from ...services.render.options import A4LayoutOptions, RenderOptions
from ...services.render.page_navigation import read_page_navigation
from ...services.render.render_cache import (
    RENDER_PAGE_CACHE,
    CachedPageFiles,
    svg_hash,
)
from ...services.render.render_service import PublicationRenderService
from ...utils.safe_xml import safe_xml_file_text, safe_xml_fromstring
from ..convert.actions import MusicXmlToJianpuAction


@dataclass(slots=True)
class _SourcePageRange:
    source_page_index: int
    start_measure_number: int | None
    end_measure_number: int | None


def _batch_render_cache_text(req: BatchRenderRequest) -> str:
    """Include source links as well as notation in the exact render identity."""
    return repr(
        (
            req.target_key,
            req.accidental_mode,
            req.instrument_profile,
            req.initial_measure_number,
            [
                (
                    page.jianpu_text,
                    page.jianpu_file_id,
                    page.musicxml_file_id,
                    page.title,
                    page.source_page_index,
                    page.text_anchors,
                )
                for page in req.pages
            ],
        )
    )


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


def _join_batch_parts(
    page_scores_list: list[list[JianpuScore]],
    initial_measure_number: int,
) -> list[JianpuScore]:
    current_measure = initial_measure_number
    for page_scores in page_scores_list:
        max_measure_count = 0
        for score in page_scores:
            count = sum(getattr(m, "repeat_count", 1) for m in score.measures)
            max_measure_count = max(max_measure_count, count)
        for score in page_scores:
            _renumber_score(score, current_measure)
        current_measure += max_measure_count

    # Each request page is parsed independently, with local page indexes.
    # Give those segments distinct indexes so score_parts joins matching
    # staves across pages instead of treating them as additional staves.
    page_offset = 0
    for page_scores in page_scores_list:
        local_pages = sorted({score.page_index for score in page_scores})
        page_indexes = {
            local: page_offset + index for index, local in enumerate(local_pages)
        }
        for score in page_scores:
            score.page_index = page_indexes[score.page_index]
        page_offset += len(local_pages)

    return [score for page_scores in page_scores_list for score in page_scores]


class RenderMusicXmlJianpuAction:
    def __init__(
        self,
        converter: MusicXmlToJianpuAction | None = None,
        render_service: PublicationRenderService | None = None,
    ) -> None:
        self.converter = converter or MusicXmlToJianpuAction()
        self.render_service = render_service or PublicationRenderService()

    def execute(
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
        return self.render_service.render_scores_svg(
            scores,
            output_path,
            title=title or first_score.title,
            show_measure_numbers=show_measure_numbers,
            measure_number_mode=measure_number_mode,
            initial_measure_number=initial_measure_number,
        )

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

    def first_score(
        self,
        musicxml_path: str | Path,
        *,
        target_key: str = "C",
        accidental_mode: AccidentalMode = "auto",
        instrument_profile: InstrumentProfile | None = None,
        title: str | None = None,
    ) -> JianpuScore:
        """只取第一个声部，其余声部会被丢弃。

        仅在确实只需要单声部预览时使用；渲染与导出请一律走 build_scores()，
        否则多声部谱面会被静默截断为第一声部。
        """
        scores = self.build_scores(
            musicxml_path,
            target_key=target_key,
            accidental_mode=accidental_mode,
            instrument_profile=instrument_profile,
            title=title,
        )
        return scores[0] if scores else JianpuScore()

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


class RenderJianpuTextAction:
    def __init__(self, render_service: PublicationRenderService | None = None) -> None:
        self.render_service = render_service or PublicationRenderService()

    def execute(
        self,
        input_path: str | Path,
        output_path: str | Path,
        *,
        title: str | None = None,
        show_measure_numbers: bool = True,
        measure_number_mode: MeasureNumberMode = "all",
    ) -> Path:
        return self.render_service.render_text_svg(
            input_path,
            output_path,
            title=title,
            show_measure_numbers=show_measure_numbers,
            measure_number_mode=measure_number_mode,
        )

    def execute_page(
        self,
        input_path: str | Path,
        output_path: str | Path,
        *,
        page_width: float,
        page_height: float,
        title: str | None = None,
        show_measure_numbers: bool = True,
        measure_number_mode: MeasureNumberMode = "all",
    ) -> Path:
        return self.render_service.render_text_page_svg(
            input_path,
            output_path,
            page_width=page_width,
            page_height=page_height,
            title=title,
            show_measure_numbers=show_measure_numbers,
            measure_number_mode=measure_number_mode,
        )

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


class RenderActions:
    def __init__(
        self,
        uploads: UploadService | None = None,
        musicxml_renderer: RenderMusicXmlJianpuAction | None = None,
        text_renderer: RenderJianpuTextAction | None = None,
    ) -> None:
        self.uploads = uploads or UploadService()
        self.musicxml_renderer = musicxml_renderer or RenderMusicXmlJianpuAction()
        self.text_renderer = text_renderer or RenderJianpuTextAction()

    def page_navigation(self, req: PageNavigationRequest) -> list[PageNavigation]:
        return read_page_navigation(self.uploads, req)

    def render_jianpu_svg(self, req: RenderJianpuSvgRequest) -> RenderJianpuSvgResponse:
        path = self.uploads.get_path(req.musicxml_file_id)
        if not path or not path.exists():
            raise MissingFileError(req.musicxml_file_id)

        svg_path = self.uploads.base_dir / f"{uuid.uuid4().hex[:12]}.svg"
        paths = self.musicxml_renderer.execute_a4_pages(
            path,
            svg_path,
            target_key=req.target_key,
            accidental_mode=req.accidental_mode,
            instrument_profile=req.instrument_profile,
            show_measure_numbers=_request_show_measure_numbers(req),
            measure_number_mode=_request_measure_number_mode(req),
            initial_measure_number=req.initial_measure_number,
            title=req.title,
            **_a4_layout_kwargs(req),
            break_beams_at_beat=req.jianpu_break_beams_at_beat,
        )
        pages = self._register_rendered_pages(paths)
        return RenderJianpuSvgResponse(
            svg_file_id=pages[0].svg_file_id,
            pages=pages,
        )

    def render_jianpu_text_svg(
        self, req: RenderJianpuTextSvgRequest
    ) -> RenderJianpuTextSvgResponse:
        normalized_text: str | None = None
        if req.jianpu_text:
            if req.text_anchors:
                normalized_text = req.jianpu_text
            else:
                try:
                    normalized_text = normalize_jianpu_text(
                        req.jianpu_text, title=req.title
                    )
                except JianpuValidationError:
                    # Rendering tolerates measure-level syntax errors, but
                    # normalization rewrites the whole document and cannot.
                    # Fall back to the raw text so the error measures still
                    # render with their markers.
                    normalized_text = req.jianpu_text
            input_path = self.uploads.base_dir / f"{uuid.uuid4().hex[:12]}.txt"
            input_path.write_text(normalized_text, encoding="utf-8")
        elif req.jianpu_file_id:
            input_path = self.uploads.get_path(req.jianpu_file_id)
            if not input_path or not input_path.exists():
                raise MissingFileError(req.jianpu_file_id)
        else:
            raise ValueError("必须提供 jianpu_text 或 jianpu_file_id")

        svg_path = self.uploads.base_dir / f"{uuid.uuid4().hex[:12]}.svg"
        ocr_blocks: list[TextBlock] | None = None
        anchor_options = {"text_anchors": req.text_anchors} if req.text_anchors else {}
        if req.page_image_file_id:
            image_path = self.uploads.get_path(req.page_image_file_id)
            if not image_path or not image_path.exists():
                raise FileNotFoundError(f"页面图片不存在：{req.page_image_file_id}")
            if req.ocr_text:
                ocr_blocks = _parse_ocr_text(req.ocr_text)
            elif req.include_ocr_text:
                ocr_blocks = create_configured_ocr_provider().recognize(image_path)
            paths = self.text_renderer.execute_a4_pages(
                input_path,
                svg_path,
                title=req.title,
                show_measure_numbers=_request_show_measure_numbers(req),
                measure_number_mode=_request_measure_number_mode(req),
                initial_measure_number=req.initial_measure_number,
                **anchor_options,
                **_a4_layout_kwargs(req),
                break_beams_at_beat=req.jianpu_break_beams_at_beat,
            )
        else:
            paths = self.text_renderer.execute_a4_pages(
                input_path,
                svg_path,
                title=req.title,
                show_measure_numbers=_request_show_measure_numbers(req),
                measure_number_mode=_request_measure_number_mode(req),
                initial_measure_number=req.initial_measure_number,
                **anchor_options,
                **_a4_layout_kwargs(req),
                break_beams_at_beat=req.jianpu_break_beams_at_beat,
            )
        pages = self._register_rendered_pages(paths)

        return RenderJianpuTextSvgResponse(
            svg_file_id=pages[0].svg_file_id,
            pages=pages,
            ocr_text=_serialize_ocr_text(ocr_blocks)
            if ocr_blocks is not None
            else None,
            jianpu_text=req.jianpu_text,
        )

    def render_live_jianpu_svg(
        self, req: LiveJianpuSvgRequest
    ) -> LiveJianpuSvgResponse:
        options = RenderOptions(
            title="",
            width=req.preview_width,
            margin=24,
            show_measure_numbers=bool(req.show_measure_numbers),
            measure_number_mode=req.measure_number_mode,
            initial_measure_number=req.initial_measure_number,
            show_title=False,
            show_page_number=False,
            break_beams_at_beat=req.jianpu_break_beams_at_beat,
            note_font=req.jianpu_note_font,
            note_weight=req.jianpu_note_weight,
        )
        if req.cursor_offset is not None:
            return render_live_measure_preview(
                req.jianpu_text, req.cursor_offset, options
            )
        else:
            svg = render_jianpu_svg(req.jianpu_text, options)
        return LiveJianpuSvgResponse(svg=svg, jianpu_text=req.jianpu_text)

    def normalize_jianpu_text(
        self, req: NormalizeJianpuTextRequest
    ) -> NormalizeJianpuTextResponse:
        return NormalizeJianpuTextResponse(
            jianpu_text=normalize_jianpu_text(req.jianpu_text, title=req.title)
        )

    def render_preserving_layout(
        self, req: PreservingLayoutRequest
    ) -> PreservingLayoutResponse:
        response = self._render_preserving_page(req, require_page_image=True)
        return PreservingLayoutResponse(**response.model_dump())

    def render_final_output(self, req: FinalRenderRequest) -> FinalRenderResponse:
        return self._render_final_a4(req)

    def render_batch_a4(self, req: BatchRenderRequest) -> BatchRenderResponse:
        return self._render_batch_flat(req, self._build_batch_scores(req))

    def measure_edit_index(
        self, req: MeasureEditIndexRequest
    ) -> MeasureEditIndexResponse:
        path = self.uploads.get_path(req.svg_file_id)
        if path is None or path.suffix.lower() != ".svg":
            return MeasureEditIndexResponse()
        svg = safe_xml_fromstring(safe_xml_file_text(path))
        embedded = svg.get("data-measure-edit-boxes")
        if embedded is not None:
            return MeasureEditIndexResponse(boxes=json.loads(embedded))
        keys = {
            element.get("data-measure-key"): element
            for element in svg.iter()
            if element.get("data-measure-key")
        }
        if not keys or req.batch is None:
            return MeasureEditIndexResponse(needs_source=bool(keys))
        parts = [
            [measure for score in part for measure in score.measures]
            for part in score_parts(self._build_batch_scores(req.batch))
        ]
        boxes = []
        for part_index, part in enumerate(parts):
            for index, measure in enumerate(part):
                group = keys.get(f"{part_index}:{index}")
                start, end = measure.source_start_utf16, measure.source_end_utf16
                if group is None or start is None or end is None:
                    continue
                # Event spans are relative to their parsed part. Measure spans
                # use the source page body, which may contain several parts.
                expected = {
                    (event.source_start_utf16, event.source_end_utf16)
                    for event in measure.events
                    if event.source_start_utf16 is not None
                }
                offsets = {
                    (
                        int(node.get("data-source-start-utf16", "-1")),
                        int(node.get("data-source-end-utf16", "-1")),
                    )
                    for node in group.iter()
                    if node.get("data-source-start-utf16", "").isdigit()
                    and node.get("data-source-end-utf16", "").isdigit()
                }
                if not offsets or not offsets <= expected:
                    continue
                boxes.append(
                    MeasureEditBox(
                        part_index=part_index,
                        index=index,
                        x=0,
                        y=0,
                        width=0,
                        height=0,
                        source_page_index=measure.source_page_index,
                        source_start=start,
                        source_end=end,
                        key=measure.source_key,
                        beats=measure.beats_per_measure,
                        beat_type=measure.beat_type,
                    )
                )
        return MeasureEditIndexResponse(boxes=boxes)

    def render_batch_measure_preview(
        self, req: BatchMeasurePreviewRequest
    ) -> BatchMeasurePreviewResponse:
        # The editor sends a bounded source slice, never a document render request.
        from ...services.render.main import render_measure_edit_draft

        return render_measure_edit_draft(req)

    def _build_batch_scores(self, req: BatchRenderRequest) -> list[JianpuScore]:
        if not req.pages:
            raise ValueError("至少需要一个待渲染页面")
        page_scores_list: list[list[JianpuScore]] = []
        document_state = DocumentState()
        for index, page in enumerate(req.pages):
            page_label = f"第 {index + 1} 页"
            if page.input_file_name:
                page_label = f"{page_label}（{page.input_file_name}）"
            try:
                page_scores = self._build_batch_page_scores(
                    req, page, document_state=document_state
                )
            except JianpuMeasureCountError as exc:
                # Keep the dedicated code so the client can show a
                # measure-count prompt instead of the generic syntax error.
                wrapped = JianpuMeasureCountError(f"{page_label}：{exc}")
                wrapped.source_page = index + 1
                raise wrapped from exc
            except JianpuValidationError as exc:
                wrapped = JianpuValidationError(f"{page_label}：{exc}")
                wrapped.source_page = index + 1
                raise wrapped from exc
            except CodedValidationError:
                raise
            except ValueError as exc:
                raise ValueError(f"{page_label}：{exc}") from exc
            source_page_index = _request_source_page_index(page, index)
            for score in page_scores:
                _tag_score_source_page(score, source_page_index)
            page_scores_list.append(page_scores)

        has_multi_part = any(len(scores) > 1 for scores in page_scores_list)

        if not has_multi_part:
            scores = [s for page_scores in page_scores_list for s in page_scores]
            _renumber_scores_continuously(
                scores, initial_measure_number=req.initial_measure_number
            )
            return scores

        return _join_batch_parts(page_scores_list, req.initial_measure_number)

    def _build_batch_publication_pages(
        self, req: BatchRenderRequest, scores: list[JianpuScore]
    ) -> list[PublicationPage]:
        return self.text_renderer.render_service.build_scores_a4_publication_pages(
            scores,
            title=_effective_title(req.title, scores),
            show_measure_numbers=_request_show_measure_numbers(req),
            measure_number_mode=_request_measure_number_mode(req),
            initial_measure_number=None,
            **_a4_layout_kwargs(req),
            break_beams_at_beat=req.jianpu_break_beams_at_beat,
            cache_key=f"batch-a4:{self.uploads.base_dir}",
            cache_text=_batch_render_cache_text(req),
        )

    def _render_batch_flat(
        self,
        req: BatchRenderRequest,
        scores: list[JianpuScore],
    ) -> BatchRenderResponse:
        source_ranges = self._batch_source_ranges(req, scores)
        effective_title = _effective_title(req.title, scores)
        # Lay out once and reuse the same pages for both the attachment
        # placement and the file write below. Keying the render cache on the
        # request text lets an unchanged document skip layout entirely and a
        # changed one redraw only the affected rows.
        publication_pages = self._build_batch_publication_pages(req, scores)
        layout_pages = project_a4_publication_pages(publication_pages, scores)
        measure_ranges_by_page = [
            _page_measure_ranges(page.measure_ranges, source_ranges)
            for page in layout_pages
        ]
        legacy_page_ocr_texts = _resolved_render_page_ocr_texts(
            req,
            measure_ranges_by_page,
        )
        placement = place_source_text_attachments(
            _aligned_source_attachments(
                req.source_pages or req.pages, scores, native_title=effective_title
            ),
            [page.svg for page in layout_pages],
            measure_ranges_by_page,
        )
        page_ocr_texts = _merge_rendered_and_legacy_ocr_texts(
            legacy_page_ocr_texts,
            placement.rendered_blocks_by_page,
            len(layout_pages),
        )
        svg_path = self.uploads.base_dir / f"{uuid.uuid4().hex[:12]}.svg"
        # Pages whose SVG is unchanged keep their previous files, so only the
        # pages an edit actually touched are written and registered again.
        cache_key = f"batch-a4:{self.uploads.base_dir}"
        previous_files = RENDER_PAGE_CACHE.get_files(cache_key)
        previous_hashes = previous_files.page_svg_hashes if previous_files else ()
        previous_ids = previous_files.page_file_ids if previous_files else ()
        page_hashes = tuple(svg_hash(page.svg) for page in publication_pages)
        reused_ids = {
            index: previous_ids[index]
            for index, digest in enumerate(page_hashes)
            if index < min(len(previous_hashes), len(previous_ids))
            and previous_hashes[index] == digest
            and all(
                self.uploads.get_path(file_id) is not None
                for file_id in previous_ids[index]
                if file_id
            )
        }
        changed_indices = [
            index for index in range(len(page_hashes)) if index not in reused_ids
        ]
        rendered_pages: list[RenderedA4FilePage] = []
        if changed_indices:
            rendered_pages = (
                self.text_renderer.render_service.write_a4_publication_pages(
                    [publication_pages[index] for index in changed_indices],
                    scores,
                    svg_path,
                    layout=_a4_layout_kwargs(req)["layout"],
                )
            )
        pages = self._register_rendered_page_results(
            rendered_pages,
            page_ocr_texts,
            measure_ranges_by_page,
            placement.rendered_blocks_by_page,
            page_count=len(publication_pages),
            changed_indices=changed_indices,
            reused_ids=reused_ids,
            measure_boxes_by_page=[page.measure_boxes for page in layout_pages],
            layout_key=_a4_layout_kwargs(req)["layout"].key,
        )
        RENDER_PAGE_CACHE.put_files(
            cache_key,
            CachedPageFiles(
                page_svg_hashes=page_hashes,
                page_file_ids=tuple(
                    (page.svg_file_id, page.render_map_file_id) for page in pages
                ),
            ),
        )
        return BatchRenderResponse(
            svg_file_id=pages[0].svg_file_id,
            pages=pages,
            page_width=pages[0].page_width,
            page_height=pages[0].page_height,
        )

    def _batch_source_ranges(
        self,
        req: BatchRenderRequest,
        rendered_scores: list[JianpuScore],
    ) -> list[_SourcePageRange]:
        source_pages = req.source_pages or req.pages
        if source_pages == req.pages:
            return _source_ranges_for_scores(rendered_scores)
        source_scores: list[JianpuScore] = []
        for index, page in enumerate(source_pages):
            score = self._build_batch_page_score(req, page)
            _tag_score_source_page(score, _request_source_page_index(page, index))
            source_scores.append(score)
        _renumber_scores_continuously(
            source_scores, initial_measure_number=req.initial_measure_number
        )
        return _source_ranges_for_scores(source_scores)

    def _render_final_a4(self, req: FinalRenderRequest) -> FinalRenderResponse:
        musicxml_path = self.uploads.get_path(req.musicxml_file_id)
        if not musicxml_path or not musicxml_path.exists():
            raise MissingFileError(req.musicxml_file_id, "MusicXML ")

        svg_path = self.uploads.base_dir / f"{uuid.uuid4().hex[:12]}.svg"
        paths = self.musicxml_renderer.execute_a4_pages(
            musicxml_path,
            svg_path,
            target_key=req.target_key,
            accidental_mode=req.accidental_mode,
            instrument_profile=req.instrument_profile,
            show_measure_numbers=_request_show_measure_numbers(req),
            measure_number_mode=_request_measure_number_mode(req),
            initial_measure_number=req.initial_measure_number,
            title=req.title,
            **_a4_layout_kwargs(req),
            break_beams_at_beat=req.jianpu_break_beams_at_beat,
        )
        pages = self._register_rendered_pages(paths)
        return FinalRenderResponse(
            svg_file_id=pages[0].svg_file_id,
            pages=pages,
            page_width=pages[0].page_width,
            page_height=pages[0].page_height,
        )

    def _render_preserving_page(
        self,
        req: FinalRenderRequest | PreservingLayoutRequest,
        *,
        require_page_image: bool,
    ) -> FinalRenderResponse:
        musicxml_path = self.uploads.get_path(req.musicxml_file_id)
        if not musicxml_path or not musicxml_path.exists():
            raise MissingFileError(req.musicxml_file_id, "MusicXML ")

        image_path = None
        page_width = 1600.0
        page_height = 1200.0
        if req.page_image_file_id:
            image_path = self.uploads.get_path(req.page_image_file_id)
            if not image_path or not image_path.exists():
                raise FileNotFoundError(f"页面图片不存在：{req.page_image_file_id}")
            page_width, page_height = image_dimensions(image_path)
        elif require_page_image:
            raise ValueError("必须提供 page_image_file_id")

        svg_path = self.uploads.base_dir / f"{uuid.uuid4().hex[:12]}.svg"
        self.musicxml_renderer.execute_page(
            musicxml_path,
            svg_path,
            page_width=page_width,
            page_height=page_height,
            target_key=req.target_key,
            accidental_mode=req.accidental_mode,
            instrument_profile=req.instrument_profile,
            show_measure_numbers=_request_show_measure_numbers(req),
            measure_number_mode=_request_measure_number_mode(req),
            title=req.title,
        )
        return FinalRenderResponse(
            svg_file_id=self.uploads.register(svg_path),
            pages=[],
            page_width=page_width,
            page_height=page_height,
        )

    def _build_batch_page_score(
        self,
        req: BatchRenderRequest,
        page: BatchRenderPageRequest,
    ) -> JianpuScore:
        scores = self._build_batch_page_scores(req, page)
        return scores[0] if scores else JianpuScore()

    def _build_batch_page_scores(
        self,
        req: BatchRenderRequest,
        page: BatchRenderPageRequest,
        *,
        document_state: DocumentState | None = None,
    ) -> list[JianpuScore]:
        state = document_state or DocumentState()
        if page.musicxml_file_id:
            musicxml_path = self.uploads.get_path(page.musicxml_file_id)
            if not musicxml_path or not musicxml_path.exists():
                raise MissingFileError(page.musicxml_file_id, "MusicXML ")
            scores = self.musicxml_renderer.build_scores(
                musicxml_path,
                target_key=req.target_key,
                instrument_profile=req.instrument_profile,
                title=page.title or req.title,
                document_state=state,
            )
            rendered_scores = [
                score_with_accidental_mode(s, accidental_mode=req.accidental_mode)
                for s in scores
            ]
            _validate_multi_part_measure_counts(rendered_scores)
            return rendered_scores
        if page.jianpu_text or page.jianpu_file_id:
            if page.jianpu_text:
                text = page.jianpu_text
            else:
                input_path = self.uploads.get_path(page.jianpu_file_id or "")
                if not input_path or not input_path.exists():
                    raise MissingFileError(page.jianpu_file_id)
                text = input_path.read_text(encoding="utf-8")
            parts = parse_jianpu_parts(
                text,
                title=page.title or req.title,
                recover=not req.strict_syntax,
                _document_state=state,
            )
            if page.text_anchors:
                apply_text_anchors_to_parts(parts, page.text_anchors)
            scores = [part.score for part in parts]
            scores = [
                score_with_accidental_mode(s, accidental_mode=req.accidental_mode)
                for s in scores
            ]
            _validate_multi_part_measure_counts(scores)
            return scores
        raise ValueError(
            "每个页面必须提供 musicxml_file_id、jianpu_text 或 jianpu_file_id"
        )

    def _register_rendered_pages(
        self, rendered_pages: list[RenderedA4FilePage]
    ) -> list[RenderedSvgPage]:
        if not rendered_pages:
            raise RenderError("渲染未生成任何 SVG 页面")
        paths_to_register: list[Path] = []
        for rendered_page in rendered_pages:
            paths_to_register.append(rendered_page.path)
            if rendered_page.render_map_path is not None:
                paths_to_register.append(rendered_page.render_map_path)
        file_ids = self.uploads.register_many(paths_to_register)
        cursor = 0
        pages: list[RenderedSvgPage] = []
        for index, rendered_page in enumerate(rendered_pages):
            svg_file_id = file_ids[cursor]
            cursor += 1
            render_map_file_id: str | None = None
            if rendered_page.render_map_path is not None:
                render_map_file_id = file_ids[cursor]
                cursor += 1
            pages.append(
                RenderedSvgPage(
                    svg_file_id=svg_file_id,
                    page_index=index,
                    page_width=1240,
                    page_height=1754,
                    render_map_file_id=render_map_file_id,
                    note_index_start=rendered_page.note_index_start,
                    note_index_end=rendered_page.note_index_end,
                    note_group_start=rendered_page.note_group_start,
                    note_group_end=rendered_page.note_group_end,
                    playback_start_tick=rendered_page.playback_start_tick,
                    playback_end_tick=rendered_page.playback_end_tick,
                    layout_key=rendered_page.layout_key,
                )
            )
        return pages

    def _register_rendered_page_results(
        self,
        rendered_pages,
        page_ocr_texts: dict[int, str],
        measure_ranges_by_page: list[list[RenderPageMeasureRange]],
        rendered_text_blocks: dict[int, list[RenderedTextBlock]] | None = None,
        *,
        page_count: int | None = None,
        changed_indices: list[int] | None = None,
        reused_ids: dict[int, tuple[str, str | None]] | None = None,
        measure_boxes_by_page: list[list] | None = None,
        layout_key: str | None = None,
    ) -> list[RenderedSvgPage]:
        """Register freshly written pages, keeping the files of unchanged ones.

        ``rendered_pages`` only covers ``changed_indices``; every other page
        reuses the file ids in ``reused_ids`` and skips writing and registering.
        """
        if page_count is None:
            if not rendered_pages:
                raise RenderError("渲染未生成任何 SVG 页面")
            page_count = len(rendered_pages)
            changed_indices = list(range(page_count))
        if not page_count:
            raise RenderError("渲染未生成任何 SVG 页面")
        changed = list(changed_indices or [])
        reused = dict(reused_ids or {})
        by_index = dict(zip(changed, rendered_pages, strict=True))
        # Register every SVG and render-map in one batch: persisting the index
        # per file costs O(files x index size) and dominated the whole render.
        paths_to_register: list[Path] = []
        for index in changed:
            rendered_page = by_index[index]
            paths_to_register.append(rendered_page.path)
            if rendered_page.render_map_path is not None:
                paths_to_register.append(rendered_page.render_map_path)
        file_ids = (
            self.uploads.register_many(paths_to_register) if paths_to_register else []
        )
        cursor = 0
        pages: list[RenderedSvgPage] = []
        for index in range(page_count):
            if index in reused:
                svg_file_id, render_map_file_id = reused[index]
                rendered_page = None
            else:
                rendered_page = by_index[index]
                svg_file_id = file_ids[cursor]
                cursor += 1
                render_map_file_id = None
                if rendered_page.render_map_path is not None:
                    render_map_file_id = file_ids[cursor]
                    cursor += 1
            pages.append(
                RenderedSvgPage(
                    svg_file_id=svg_file_id,
                    page_index=index,
                    page_width=1240,
                    page_height=1754,
                    measure_ranges=measure_ranges_by_page[index]
                    if index < len(measure_ranges_by_page)
                    else [],
                    measure_boxes=[
                        RenderPageMeasureBox(
                            index=box.index,
                            part_index=box.part_index,
                            x=box.x,
                            y=box.y,
                            width=box.width,
                            height=box.height,
                            measure_number=box.measure_number,
                            source_start=box.source_start,
                            source_end=box.source_end,
                            raw_text=box.raw_text,
                            source_page_index=box.source_page_index,
                        )
                        for box in (
                            measure_boxes_by_page[index]
                            if measure_boxes_by_page is not None
                            and index < len(measure_boxes_by_page)
                            else (
                                getattr(rendered_page, "measure_boxes", [])
                                if rendered_page is not None
                                else []
                            )
                        )
                    ],
                    ocr_text=page_ocr_texts.get(index, ""),
                    render_map_file_id=render_map_file_id,
                    note_index_start=(
                        rendered_page.note_index_start
                        if rendered_page is not None
                        else None
                    ),
                    note_index_end=(
                        rendered_page.note_index_end
                        if rendered_page is not None
                        else None
                    ),
                    note_group_start=(
                        rendered_page.note_group_start
                        if rendered_page is not None
                        else None
                    ),
                    note_group_end=(
                        rendered_page.note_group_end
                        if rendered_page is not None
                        else None
                    ),
                    playback_start_tick=(
                        rendered_page.playback_start_tick
                        if rendered_page is not None
                        else None
                    ),
                    playback_end_tick=(
                        rendered_page.playback_end_tick
                        if rendered_page is not None
                        else None
                    ),
                    text_blocks=(rendered_text_blocks or {}).get(index, []),
                    layout_key=(
                        rendered_page.layout_key
                        if rendered_page is not None
                        else (layout_key or "")
                    ),
                )
            )
        return pages


def _a4_layout_kwargs(req) -> dict[str, object]:
    return {
        "layout": A4LayoutOptions(
            content_scale_percent=req.jianpu_content_scale_percent,
            system_gap_percent=req.jianpu_system_gap_percent,
            short_note_gap_percent=req.jianpu_short_note_gap_percent,
            beat_gap_percent=req.jianpu_beat_gap_percent,
            break_beams_at_beat=req.jianpu_break_beams_at_beat,
            measures_per_system=req.jianpu_measures_per_system,
            margin_top_mm=req.jianpu_margin_top_mm,
            margin_bottom_mm=req.jianpu_margin_bottom_mm,
            margin_left_mm=req.jianpu_margin_left_mm,
            margin_right_mm=req.jianpu_margin_right_mm,
            header_gap_mm=req.jianpu_header_gap_mm,
            footer_protection_mm=req.jianpu_footer_protection_mm,
            note_font=req.jianpu_note_font,
            note_weight=req.jianpu_note_weight,
            note_size_percent=req.jianpu_note_size_percent,
            lyric_size_percent=req.jianpu_lyric_size_percent,
            title_size_percent=req.jianpu_title_size_percent,
            annotation_size_percent=req.jianpu_annotation_size_percent,
            part_gap_percent=req.jianpu_part_gap_percent,
            voice_gap_percent=req.jianpu_voice_gap_percent,
            lyric_line_gap_percent=req.jianpu_lyric_line_gap_percent,
            balance_systems=req.jianpu_balance_systems,
            system_gap_px=req.jianpu_system_gap_px,
            part_gap_px=req.jianpu_part_gap_px,
            voice_gap_px=req.jianpu_voice_gap_px,
            lyric_line_gap_px=req.jianpu_lyric_line_gap_px,
            lyric_note_gap_px=req.jianpu_lyric_note_gap_px,
            lyric_note_gap_percent=req.jianpu_lyric_note_gap_percent,
        )
    }


def _validate_multi_part_measure_counts(scores: list[JianpuScore]) -> None:
    mismatch = find_measure_count_mismatch(scores)
    if mismatch is None:
        return
    error = JianpuMeasureCountError(diagnostic_text(mismatch[1]))
    error.localized = mismatch[1]
    raise error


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


def _tag_score_source_page(score: JianpuScore, source_page_index: int) -> None:
    prefix = f"p{source_page_index}|"
    for measure in score.measures:
        measure.source_page_index = source_page_index
        for event in measure.events:
            event.source_ids = [
                source_id if source_id.startswith(prefix) else f"{prefix}{source_id}"
                for source_id in event.source_ids
            ]
            event.source_roles = {
                role: [
                    source_id
                    if source_id.startswith(prefix)
                    else f"{prefix}{source_id}"
                    for source_id in source_ids
                ]
                for role, source_ids in event.source_roles.items()
            }


def _request_source_page_index(
    page: BatchRenderPageRequest,
    fallback: int,
) -> int:
    if page.source_page_index is None:
        return fallback
    return page.source_page_index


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


def _source_page_for_index(
    pages: list[BatchRenderPageRequest],
    source_page_index: int,
) -> BatchRenderPageRequest | None:
    for index, page in enumerate(pages):
        if _request_source_page_index(page, index) == source_page_index:
            return page
    return None


def _source_ranges_for_scores(scores: list[JianpuScore]) -> list[_SourcePageRange]:
    ranges: list[_SourcePageRange] = []
    for index, score in enumerate(scores):
        starts: list[int] = []
        ends: list[int] = []
        for measure in score.measures:
            start = _measure_number_as_int(measure.display_number)
            if start is None:
                continue
            repeat_count = max(1, int(getattr(measure, "repeat_count", 1) or 1))
            starts.append(start)
            ends.append(start + repeat_count - 1)
        ranges.append(
            _SourcePageRange(
                source_page_index=(
                    next(
                        (
                            measure.source_page_index
                            for measure in score.measures
                            if measure.source_page_index is not None
                        ),
                        index,
                    )
                ),
                start_measure_number=min(starts) if starts else None,
                end_measure_number=max(ends) if ends else None,
            )
        )
    return ranges


def _page_measure_ranges(
    page_ranges: list[A4MeasureRange],
    source_ranges: list[_SourcePageRange],
) -> list[RenderPageMeasureRange]:
    page_start, page_end = _measure_bounds(page_ranges)
    if page_start is None or page_end is None or not source_ranges:
        return [
            RenderPageMeasureRange(
                source_page_index=item.source_page_index,
                start_measure_number=item.start_measure_number,
                end_measure_number=item.end_measure_number,
            )
            for item in page_ranges
        ]
    ranges: list[RenderPageMeasureRange] = []
    for item in source_ranges:
        if item.start_measure_number is None or item.end_measure_number is None:
            continue
        start = max(page_start, item.start_measure_number)
        end = min(page_end, item.end_measure_number)
        if start <= end:
            ranges.append(
                RenderPageMeasureRange(
                    source_page_index=item.source_page_index,
                    start_measure_number=start,
                    end_measure_number=end,
                )
            )
    return ranges or [
        RenderPageMeasureRange(
            source_page_index=item.source_page_index,
            start_measure_number=item.start_measure_number,
            end_measure_number=item.end_measure_number,
        )
        for item in page_ranges
    ]


def _measure_bounds(
    ranges: list[A4MeasureRange],
) -> tuple[int | None, int | None]:
    starts = [
        item.start_measure_number
        for item in ranges
        if item.start_measure_number is not None
    ]
    ends = [
        item.end_measure_number
        for item in ranges
        if item.end_measure_number is not None
    ]
    if not starts or not ends:
        return None, None
    return min(starts), max(ends)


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


def _merge_rendered_and_legacy_ocr_texts(
    legacy: dict[int, str],
    rendered: dict[int, list[RenderedTextBlock]],
    page_count: int,
) -> dict[int, str]:
    result: dict[int, str] = {}
    for page_index in range(page_count):
        legacy_items = _load_legacy_ocr_items(legacy.get(page_index, ""))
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
        items = [*legacy_items, *rendered_items]
        result[page_index] = json.dumps(items, ensure_ascii=False) if items else ""
    return result


def _load_legacy_ocr_items(payload: str) -> list[dict[str, object]]:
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
        item
        for item in _load_legacy_ocr_items(payload)
        if not item.get("sourceAttachmentId") and not item.get("source_attachment_id")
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


def _measure_number_as_int(value: object) -> int | None:
    text = str(value or "").strip()
    return int(text) if text.isdigit() else None


def _request_measure_number_mode(req) -> MeasureNumberMode:
    if getattr(req, "show_measure_numbers", None) is False:
        return "none"
    return getattr(req, "measure_number_mode", "all")


def _show_measure_numbers(mode: MeasureNumberMode) -> bool:
    return mode != "none"


def _request_show_measure_numbers(req) -> bool:
    return _show_measure_numbers(_request_measure_number_mode(req))


def _renumber_score(score: JianpuScore, start: int) -> None:
    current = start
    for measure in score.measures:
        measure.display_number = current
        for block in measure.text_blocks:
            if block.role == "measure_number":
                block.text = str(current)
                block.measure_number = current
        current += getattr(measure, "repeat_count", 1)


def _renumber_scores_continuously(
    scores: list[JianpuScore],
    *,
    initial_measure_number: int | None = None,
) -> None:
    current: int | None = initial_measure_number
    for score in scores:
        if current is None:
            current = _first_measure_number(score) or 1
        _renumber_score(score, current)
        current += sum(
            getattr(measure, "repeat_count", 1) for measure in score.measures
        )


def _first_measure_number(score: JianpuScore) -> int | None:
    for measure in score.measures:
        raw = str(measure.display_number).strip()
        if raw.isdigit():
            return int(raw)
    return None
