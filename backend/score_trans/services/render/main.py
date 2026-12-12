"""Public rendering facade backed exclusively by the publication engine."""

from __future__ import annotations

import re
from dataclasses import replace

from ...domain.jianpu import parse_jianpu_score
from ...domain.parse.jianpu_text import parse_jianpu_parts
from ...domain.parse.live_jianpu import select_live_measure
from ...domain.playback_timeline import score_parts
from ...models.common.errors import JianpuValidationError, RenderError
from ...models.render.schemas import (
    BatchMeasurePreviewRequest,
    BatchMeasurePreviewResponse,
    LiveJianpuSvgResponse,
)
from ...models.score import DocumentState, JianpuScore
from .engraving.incremental import RenderPlanCache
from .engraving.layout_types import PublicationPage
from .engraving.renderer import PublicationRenderer
from .options import A4LayoutOptions, RenderOptions
from .publication_pages import RenderedA4Page, _public_page
from .publication_style import _a4_renderer, _style_from_options


def render_jianpu_svg(
    jianpu_text: str | JianpuScore, options: RenderOptions | None = None
) -> str:
    options = options or RenderOptions()
    score = (
        jianpu_text
        if isinstance(jianpu_text, JianpuScore)
        else parse_jianpu_score(jianpu_text, title=options.title)
    )
    if not isinstance(jianpu_text, JianpuScore) and options.title is None:
        options = replace(options, title=score.title)
    return render_score_svg(score, options)


def render_live_measure_preview(
    jianpu_text: str,
    cursor_offset: int,
    options: RenderOptions | None = None,
) -> LiveJianpuSvgResponse:
    options = options or RenderOptions(title="")
    selection = select_live_measure(
        jianpu_text,
        cursor_offset,
        initial_measure_number=options.initial_measure_number or 1,
    )
    svg = render_score_svg(
        selection.score,
        replace(options, initial_measure_number=selection.initial_measure_number),
    )
    return LiveJianpuSvgResponse(
        svg=svg, jianpu_text=jianpu_text, warnings=selection.warnings
    )


def render_measure_edit_draft(
    req: BatchMeasurePreviewRequest,
) -> BatchMeasurePreviewResponse:
    if re.search(r"^\s*//\s*@(?:page|part)\b", req.draft, re.MULTILINE):
        return BatchMeasurePreviewResponse(error="请在源码中编辑分页和声部标记")
    if not req.draft.strip():
        return BatchMeasurePreviewResponse()
    try:
        parts = parse_jianpu_parts(
            req.draft,
            _document_state=DocumentState(
                key=req.key,
                beats=req.beats,
                beat_type=req.beat_type,
            ),
        )
        scores = [part.score for part in parts]
        return BatchMeasurePreviewResponse(
            svg=render_scores_svg(
                scores,
                RenderOptions(
                    measure_number_mode="none",
                    show_title=False,
                    show_page_number=False,
                    break_beams_at_beat=req.break_beams_at_beat,
                    note_font=req.jianpu_note_font,
                    note_weight=req.jianpu_note_weight,
                ),
            )
        )
    except (JianpuValidationError, RenderError, ValueError) as error:
        return BatchMeasurePreviewResponse(error=str(error))


def render_score_page(
    score: JianpuScore, options: RenderOptions | None = None
) -> PublicationPage:
    options = options or RenderOptions(title=score.title)
    style = _style_from_options(options, page_width=float(options.width))
    estimated_height = max(420.0, 270.0 + len(score.measures) * 150.0)
    style = replace(style, page_height=estimated_height)
    pages = PublicationRenderer(style).render_scores(
        [score],
        fit_content_height=True,
        title=options.title or score.title,
        measure_number_mode=options.measure_number_mode,
        initial_measure_number=options.initial_measure_number,
        show_title=options.show_title,
        show_page_number=options.show_page_number,
    )
    if len(pages) != 1:
        raise RenderError("单页渲染空间不足；请使用 A4 分页渲染入口")
    return pages[0]


def render_score_svg(score: JianpuScore, options: RenderOptions | None = None) -> str:
    return render_score_page(score, options).svg


def render_scores_svg(
    scores: list[JianpuScore], options: RenderOptions | None = None
) -> str:
    """多声部版本，与 render_score_svg 对应，页面高度按内容自动估算。"""
    first = scores[0] if scores else JianpuScore()
    options = options or RenderOptions(title=first.title)
    style = _style_from_options(options, page_width=float(options.width))
    measure_count = max((len(score.measures) for score in scores), default=0)
    part_count = max(len(scores), 1)
    estimated_height = max(420.0, 270.0 + measure_count * 150.0 * part_count)
    style = replace(style, page_height=estimated_height)
    pages = PublicationRenderer(style).render_scores(
        scores,
        fit_content_height=True,
        title=options.title or first.title,
        measure_number_mode=options.measure_number_mode,
        initial_measure_number=options.initial_measure_number,
        show_title=options.show_title,
        show_page_number=options.show_page_number,
    )
    if len(pages) != 1:
        raise RenderError("单页渲染空间不足；请使用 A4 分页渲染入口")
    return pages[0].svg


def render_scores_page_svg(
    scores: list[JianpuScore],
    *,
    page_width: float,
    page_height: float,
    options: RenderOptions | None = None,
) -> str:
    """多声部版本，与 render_score_page_svg 对应，使用固定页面尺寸。"""
    first = scores[0] if scores else JianpuScore()
    options = options or RenderOptions(title=first.title)
    style = _style_from_options(options, page_width=page_width, page_height=page_height)
    pages = PublicationRenderer(style).render_scores(
        scores,
        title=options.title or first.title,
        measure_number_mode=options.measure_number_mode,
        initial_measure_number=options.initial_measure_number,
    )
    if len(pages) != 1:
        raise RenderError("请求的页面尺寸无法容纳全部谱面内容")
    return pages[0].svg


def render_jianpu_page_svg(
    jianpu_text: str,
    *,
    page_width: float,
    page_height: float,
    title: str | None = None,
    options: RenderOptions | None = None,
) -> str:
    score = parse_jianpu_score(jianpu_text, title=title)
    return render_score_page_svg(
        score,
        page_width=page_width,
        page_height=page_height,
        options=options or RenderOptions(title=title),
    )


def render_score_page_svg(
    score: JianpuScore,
    *,
    page_width: float,
    page_height: float,
    options: RenderOptions | None = None,
) -> str:
    options = options or RenderOptions(title=score.title)
    style = _style_from_options(options, page_width=page_width, page_height=page_height)
    pages = PublicationRenderer(style).render_scores(
        [score],
        title=options.title or score.title,
        measure_number_mode=options.measure_number_mode,
        initial_measure_number=options.initial_measure_number,
    )
    if len(pages) != 1:
        raise RenderError("请求的页面尺寸无法容纳全部谱面内容")
    return pages[0].svg


def project_a4_publication_pages(
    pages: list[PublicationPage],
    scores: list[JianpuScore],
) -> list[RenderedA4Page]:
    """Project full pages into the public shape, keeping measure boxes."""
    parts = score_parts(scores) if scores else []
    return [_public_page(page, parts=parts) for page in pages]


def render_scores_a4_publication_pages(
    scores: list[JianpuScore],
    options: RenderOptions | None = None,
    layout: A4LayoutOptions | None = None,
    *,
    verify_geometry: bool = True,
    plan_cache: RenderPlanCache | None = None,
    out_cache: RenderPlanCache | None = None,
) -> list[PublicationPage]:
    """Lay out once and keep the full pages, so callers can write them later.

    ``render_scores_a4_pages`` projects away the scene; this keeps it so the
    result can still be written to disk without a second layout pass.

    ``verify_geometry=False`` skips the geometry QA pass (~21% of layout time).
    It only populates ``scene.geometry_issues``, so it is safe to skip for
    interactive previews but should stay on for export.

    ``plan_cache`` / ``out_cache`` enable row-level reuse across renders: see
    ``engraving/incremental.py``.
    """
    options = options or RenderOptions(title=(scores[0].title if scores else None))
    layout = layout or A4LayoutOptions()
    renderer = _a4_renderer(options, layout)
    return renderer.render_scores(
        scores,
        title=options.title,
        measure_number_mode=options.measure_number_mode,
        initial_measure_number=options.initial_measure_number,
        verify_geometry=verify_geometry,
        plan_cache=plan_cache,
        out_cache=out_cache,
    )


def render_scores_a4_pages(
    scores: list[JianpuScore],
    options: RenderOptions | None = None,
    layout: A4LayoutOptions | None = None,
) -> list[RenderedA4Page]:
    options = options or RenderOptions(title=(scores[0].title if scores else None))
    layout = layout or A4LayoutOptions()
    renderer = _a4_renderer(options, layout)
    pages = renderer.render_scores(
        scores,
        title=options.title,
        measure_number_mode=options.measure_number_mode,
        initial_measure_number=options.initial_measure_number,
    )
    return [
        _public_page(page, parts=score_parts(scores) if scores else [])
        for page in pages
    ]
