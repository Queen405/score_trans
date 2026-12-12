"""按排版顺序写出 SVG 和定位数据。写文件使用的页码与屏幕页码保持一致。"""

from __future__ import annotations

from pathlib import Path

from ...domain.playback_timeline import score_parts
from ...models.common.types import MeasureNumberMode
from ...models.score import JianpuScore
from .engraving.layout_types import PublicationPage
from .main import (
    render_jianpu_page_svg,
    render_jianpu_svg,
    render_score_page_svg,
    render_score_svg,
    render_scores_page_svg,
    render_scores_svg,
)
from .options import A4LayoutOptions, RenderOptions
from .publication_pages import RenderedA4FilePage, _measure_boxes, _ranges
from .publication_style import _a4_renderer


def render_scores_a4_pages_to_files(
    scores: list[JianpuScore],
    output_path: Path,
    *,
    title: str | None = None,
    measure_number_mode: MeasureNumberMode = "all",
    initial_measure_number: int | None = 1,
    layout: A4LayoutOptions | None = None,
) -> list[RenderedA4FilePage]:
    return render_scores_a4_page_results_to_files(
        scores,
        output_path,
        title=title,
        measure_number_mode=measure_number_mode,
        initial_measure_number=initial_measure_number,
        layout=layout,
    )


def render_scores_a4_page_results_to_files(
    scores: list[JianpuScore],
    output_path: Path,
    *,
    title: str | None = None,
    measure_number_mode: MeasureNumberMode = "all",
    initial_measure_number: int | None = 1,
    layout: A4LayoutOptions | None = None,
    playback_group_offset: int = 0,
    playback_tick_offset: int = 0,
    show_title: bool = True,
    page_index_offset: int = 0,
) -> list[RenderedA4FilePage]:
    options = RenderOptions(
        title=title or (scores[0].title if scores else None),
        measure_number_mode=measure_number_mode,
        initial_measure_number=initial_measure_number,
    )
    layout = layout or A4LayoutOptions()
    renderer = _a4_renderer(options, layout)
    pages = renderer.render_scores(
        scores,
        title=options.title,
        measure_number_mode=options.measure_number_mode,
        playback_group_offset=playback_group_offset,
        playback_tick_offset=playback_tick_offset,
        show_title=show_title,
        page_index_offset=page_index_offset,
    )
    paths = renderer.write_pages(pages, output_path)
    parts = score_parts(scores) if scores else []
    return [
        RenderedA4FilePage(
            path=path,
            measure_ranges=_ranges(page.measure_ranges),
            measure_boxes=_measure_boxes(page.scene.measure_boxes, parts=parts),
            note_index_start=page.note_index_start,
            note_index_end=page.note_index_end,
            note_group_start=page.note_group_start,
            note_group_end=page.note_group_end,
            playback_start_tick=page.playback_start_tick,
            playback_end_tick=page.playback_end_tick,
            render_map_path=path.with_suffix(".render-map.json"),
            layout_key=layout.key,
        )
        for page, path in zip(pages, paths, strict=True)
    ]


def write_rendered_a4_pages_to_files(
    pages: list[PublicationPage],
    scores: list[JianpuScore],
    output_path: Path,
    *,
    layout: A4LayoutOptions | None = None,
) -> list[RenderedA4FilePage]:
    """Write already-rendered pages, skipping a second layout pass.

    ``render_scores_a4_page_results_to_files`` lays out and then writes in one
    call. Callers that already hold ``PublicationPage`` objects (because they
    needed the SVG text first) can reuse them here instead of paying for the
    whole layout twice.
    """
    layout = layout or A4LayoutOptions()
    renderer = _a4_renderer(RenderOptions(title=None), layout)
    paths = renderer.write_pages(pages, output_path)
    parts = score_parts(scores) if scores else []
    return [
        RenderedA4FilePage(
            path=path,
            measure_ranges=_ranges(page.measure_ranges),
            measure_boxes=_measure_boxes(page.scene.measure_boxes, parts=parts),
            note_index_start=page.note_index_start,
            note_index_end=page.note_index_end,
            note_group_start=page.note_group_start,
            note_group_end=page.note_group_end,
            playback_start_tick=page.playback_start_tick,
            playback_end_tick=page.playback_end_tick,
            render_map_path=path.with_suffix(".render-map.json"),
            layout_key=layout.key,
        )
        for page, path in zip(pages, paths, strict=True)
    ]


def render_jianpu_file_to_svg(
    input_path: Path,
    output_path: Path,
    *,
    title: str | None = None,
    measure_number_mode: MeasureNumberMode = "all",
    initial_measure_number: int | None = 1,
) -> Path:
    svg = render_jianpu_svg(
        input_path.read_text(encoding="utf-8"),
        RenderOptions(
            title=title,
            measure_number_mode=measure_number_mode,
            initial_measure_number=initial_measure_number,
        ),
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(svg, encoding="utf-8")
    return output_path


def render_jianpu_page_file_to_svg(
    input_path: Path,
    output_path: Path,
    *,
    page_width: float,
    page_height: float,
    title: str | None = None,
    measure_number_mode: MeasureNumberMode = "all",
    initial_measure_number: int | None = 1,
) -> Path:
    svg = render_jianpu_page_svg(
        input_path.read_text(encoding="utf-8"),
        page_width=page_width,
        page_height=page_height,
        title=title,
        options=RenderOptions(
            title=title,
            measure_number_mode=measure_number_mode,
            initial_measure_number=initial_measure_number,
        ),
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(svg, encoding="utf-8")
    return output_path


def render_score_file_to_svg(
    score: JianpuScore,
    output_path: Path,
    *,
    title: str | None = None,
    measure_number_mode: MeasureNumberMode = "all",
    initial_measure_number: int | None = 1,
) -> Path:
    svg = render_score_svg(
        score,
        RenderOptions(
            title=title or score.title,
            measure_number_mode=measure_number_mode,
            initial_measure_number=initial_measure_number,
        ),
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(svg, encoding="utf-8")
    return output_path


def render_score_page_file_to_svg(
    score: JianpuScore,
    output_path: Path,
    *,
    page_width: float,
    page_height: float,
    title: str | None = None,
    measure_number_mode: MeasureNumberMode = "all",
    initial_measure_number: int | None = 1,
) -> Path:
    svg = render_score_page_svg(
        score,
        page_width=page_width,
        page_height=page_height,
        options=RenderOptions(
            title=title or score.title,
            measure_number_mode=measure_number_mode,
            initial_measure_number=initial_measure_number,
        ),
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(svg, encoding="utf-8")
    return output_path


def render_scores_file_to_svg(
    scores: list[JianpuScore],
    output_path: Path,
    *,
    title: str | None = None,
    measure_number_mode: MeasureNumberMode = "all",
    initial_measure_number: int | None = 1,
) -> Path:
    """多声部版本，与 render_score_file_to_svg 对应。"""
    first = scores[0] if scores else JianpuScore()
    svg = render_scores_svg(
        scores,
        RenderOptions(
            title=title or first.title,
            measure_number_mode=measure_number_mode,
            initial_measure_number=initial_measure_number,
        ),
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(svg, encoding="utf-8")
    return output_path


def render_scores_page_file_to_svg(
    scores: list[JianpuScore],
    output_path: Path,
    *,
    page_width: float,
    page_height: float,
    title: str | None = None,
    measure_number_mode: MeasureNumberMode = "all",
    initial_measure_number: int | None = 1,
) -> Path:
    """多声部版本，与 render_score_page_file_to_svg 对应。"""
    first = scores[0] if scores else JianpuScore()
    svg = render_scores_page_svg(
        scores,
        page_width=page_width,
        page_height=page_height,
        options=RenderOptions(
            title=title or first.title,
            measure_number_mode=measure_number_mode,
            initial_measure_number=initial_measure_number,
        ),
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(svg, encoding="utf-8")
    return output_path
