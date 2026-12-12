"""整批只排版一次，先投影来源和文字，再按页摘要决定写盘范围。"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from ...domain.accidentals import score_with_accidental_mode
from ...domain.parse.jianpu_text import parse_jianpu_parts
from ...domain.provenance import apply_text_anchors_to_parts
from ...domain.text_placement import place_source_text_attachments
from ...models.common.errors import (
    CodedValidationError,
    JianpuMeasureCountError,
    JianpuValidationError,
)
from ...models.common.types import (
    MeasureNumberMode,
)
from ...models.render.schemas import (
    BatchRenderPageRequest,
    BatchRenderRequest,
    BatchRenderResponse,
)
from ...models.score import DocumentState, JianpuScore
from ...services.files.upload_service import UploadService
from ...services.render import RenderedA4FilePage
from ...services.render.main import (
    PublicationPage,
    project_a4_publication_pages,
)
from ...services.render.options import A4LayoutOptions
from ...services.render.render_cache import (
    RENDER_PAGE_CACHE,
    CachedPageFiles,
    svg_hash,
)
from .page_files import register_batch_pages
from .page_text import (
    _aligned_source_attachments,
    _resolved_render_page_ocr_texts,
    combine_page_text,
)
from .score_input import (
    TextPublication,
    XmlPublication,
    _effective_title,
    _validate_multi_part_measure_counts,
)
from .source_ranges import (
    _join_batch_parts,
    _page_measure_ranges,
    _renumber_scores_continuously,
    _request_source_page_index,
    _source_ranges_for_scores,
    _SourcePageRange,
    _tag_score_source_page,
)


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


def _request_measure_number_mode(req) -> MeasureNumberMode:
    if getattr(req, "show_measure_numbers", None) is False:
        return "none"
    return getattr(req, "measure_number_mode", "all")


def _show_measure_numbers(mode: MeasureNumberMode) -> bool:
    return mode != "none"


def _request_show_measure_numbers(req) -> bool:
    return _show_measure_numbers(_request_measure_number_mode(req))


@dataclass(slots=True)
class BatchPublication:
    uploads: UploadService
    musicxml_renderer: XmlPublication
    text_renderer: TextPublication

    def render(self, req: BatchRenderRequest) -> BatchRenderResponse:
        return self._render_batch_flat(req, self._build_batch_scores(req))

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
                raise JianpuMeasureCountError(f"{page_label}：{exc}") from exc
            except JianpuValidationError as exc:
                raise JianpuValidationError(f"{page_label}：{exc}") from exc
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
        self,
        req: BatchRenderRequest,
        scores: list[JianpuScore],
        layout: A4LayoutOptions,
    ) -> list[PublicationPage]:
        return self.text_renderer.render_service.build_scores_a4_publication_pages(
            scores,
            title=_effective_title(req.title, scores),
            show_measure_numbers=_request_show_measure_numbers(req),
            measure_number_mode=_request_measure_number_mode(req),
            initial_measure_number=None,
            layout=layout,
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
        layout = A4LayoutOptions.from_request(req)
        publication_pages = self._build_batch_publication_pages(req, scores, layout)
        layout_pages = project_a4_publication_pages(publication_pages, scores)
        measure_ranges_by_page = [
            _page_measure_ranges(page.measure_ranges, source_ranges)
            for page in layout_pages
        ]
        manual_texts = _resolved_render_page_ocr_texts(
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
        page_ocr_texts = combine_page_text(
            manual_texts,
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
                    layout=layout,
                )
            )
        pages = register_batch_pages(
            self.uploads,
            rendered_pages,
            page_ocr_texts,
            measure_ranges_by_page,
            placement.rendered_blocks_by_page,
            page_count=len(publication_pages),
            changed_indices=changed_indices,
            reused_ids=reused_ids,
            measure_boxes_by_page=[page.measure_boxes for page in layout_pages],
            layout_key=layout.key,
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
                raise FileNotFoundError(f"MusicXML 文件不存在：{page.musicxml_file_id}")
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
                    raise FileNotFoundError(f"文件不存在：{page.jianpu_file_id}")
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
