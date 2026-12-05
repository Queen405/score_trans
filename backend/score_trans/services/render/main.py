"""Public rendering facade backed exclusively by the publication engine."""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

from ...domain.jianpu import parse_jianpu_score
from ...domain.parse.live_jianpu import (
    collect_live_document,
    project_live_measure,
    select_live_measure,
)
from ...models.render.schemas import (
    LiveJianpuDocumentResponse,
    LiveJianpuMeasurePreview,
    LiveJianpuSegmentPreview,
    LiveJianpuSvgResponse,
)
from ...models.common.errors import RenderError
from ...models.score import JianpuScore
from .engraving.renderer import MeasureRange, PublicationPage, PublicationRenderer
from .engraving.style import PublicationStyle
from ...models.render.layout import (
    A4_UNITS_PER_MM,
    CSS_PX_PER_MM,
    DEFAULT_SHORT_NOTE_GAP_PERCENT,
)
from .options import A4LayoutOptions, RenderOptions

A4_PAGE_WIDTH = 1240
A4_PAGE_HEIGHT = 1754


@dataclass(slots=True)
class A4MeasureRange:
    source_page_index: int
    start_measure_number: int | None
    end_measure_number: int | None


@dataclass(slots=True)
class RenderedA4Page:
    svg: str
    measure_ranges: list[A4MeasureRange]
    note_index_start: int | None = None
    note_index_end: int | None = None
    note_group_start: int | None = None
    note_group_end: int | None = None
    playback_start_tick: int | None = None
    playback_end_tick: int | None = None
    layout_key: str = ""


@dataclass(slots=True)
class RenderedA4FilePage:
    path: Path
    measure_ranges: list[A4MeasureRange]
    note_index_start: int | None = None
    note_index_end: int | None = None
    note_group_start: int | None = None
    note_group_end: int | None = None
    playback_start_tick: int | None = None
    playback_end_tick: int | None = None
    render_map_path: Path | None = None
    layout_key: str = ""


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


def render_live_measure_svg(
    jianpu_text: str,
    cursor_offset: int,
    options: RenderOptions | None = None,
) -> str:
    return render_live_measure_preview(jianpu_text, cursor_offset, options).svg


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


def render_live_document_preview(
    jianpu_text: str,
    options: RenderOptions | None = None,
) -> LiveJianpuDocumentResponse:
    options = options or RenderOptions(title="")
    segments = collect_live_document(
        jianpu_text,
        initial_measure_number=options.initial_measure_number or 1,
    )
    rendered_segments: list[LiveJianpuSegmentPreview] = []
    for segment in segments:
        measures: list[LiveJianpuMeasurePreview] = []
        for item in segment.measures:
            svg: str | None = None
            if item.error is None:
                measure = project_live_measure(item.score.measures, item.measure_index)
                single = replace(
                    item.score,
                    title="",
                    measures=[measure],
                )
                single.part_name = segment.part_name
                single.part_index = segment.part_index
                single.page_index = segment.page_index
                svg = render_score_svg(
                    single,
                    replace(
                        options,
                        initial_measure_number=item.measure_number,
                    ),
                )
            measures.append(
                LiveJianpuMeasurePreview(
                    index=item.index,
                    part_index=item.part_index,
                    page_index=item.page_index,
                    part_name=item.part_name,
                    measure_index=item.measure_index,
                    measure_number=item.measure_number,
                    source_start=item.source_start,
                    source_end=item.source_end,
                    raw_text=item.raw_text,
                    svg=svg,
                    error=item.error,
                    warnings=item.warnings,
                )
            )
        rendered_segments.append(
            LiveJianpuSegmentPreview(
                index=segment.index,
                part_index=segment.part_index,
                page_index=segment.page_index,
                part_name=segment.part_name,
                title=segment.title,
                target_key=segment.target_key,
                beats=segment.beats,
                beat_type=segment.beat_type,
                tempo=segment.tempo,
                header_start=segment.header_start,
                header_end=segment.header_end,
                header_text=segment.header_text,
                tail_start=segment.tail_start,
                tail_end=segment.tail_end,
                tail_text=segment.tail_text,
                error=segment.error,
                measures=measures,
            )
        )
    return LiveJianpuDocumentResponse(
        segments=rendered_segments,
        jianpu_text=jianpu_text,
    )


def render_score_svg(score: JianpuScore, options: RenderOptions | None = None) -> str:
    options = options or RenderOptions(title=score.title)
    style = _style_from_options(options, page_width=float(options.width))
    estimated_height = max(420.0, 270.0 + len(score.measures) * 150.0)
    style = replace(style, page_height=estimated_height)
    pages = PublicationRenderer(style).render_scores(
        [score],
        fit_content_height=True,
        title=options.title or score.title,
        show_measure_numbers=options.show_measure_numbers,
        measure_number_mode=options.measure_number_mode,
        initial_measure_number=options.initial_measure_number,
        show_title=options.show_title,
        show_page_number=options.show_page_number,
    )
    if len(pages) != 1:
        raise RenderError("单页渲染空间不足；请使用 A4 分页渲染入口")
    return pages[0].svg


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
        show_measure_numbers=options.show_measure_numbers,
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
        show_measure_numbers=options.show_measure_numbers,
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
        show_measure_numbers=options.show_measure_numbers,
        measure_number_mode=options.measure_number_mode,
        initial_measure_number=options.initial_measure_number,
    )
    if len(pages) != 1:
        raise RenderError("请求的页面尺寸无法容纳全部谱面内容")
    return pages[0].svg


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
        show_measure_numbers=options.show_measure_numbers,
        measure_number_mode=options.measure_number_mode,
        initial_measure_number=options.initial_measure_number,
    )
    return [_public_page(page) for page in pages]


def render_score_a4_pages_to_files(
    score: JianpuScore,
    output_path: Path,
    *,
    title: str | None = None,
    show_measure_numbers: bool | None = None,
    measure_number_mode=None,
    initial_measure_number: int | None = 1,
    layout: A4LayoutOptions | None = None,
    playback_group_offset: int = 0,
    playback_tick_offset: int = 0,
    show_title: bool = True,
) -> list[RenderedA4FilePage]:
    return render_scores_a4_pages_to_files(
        [score],
        output_path,
        title=title,
        show_measure_numbers=show_measure_numbers,
        measure_number_mode=measure_number_mode,
        initial_measure_number=initial_measure_number,
        layout=layout,
    )


def render_scores_a4_pages_to_files(
    scores: list[JianpuScore],
    output_path: Path,
    *,
    title: str | None = None,
    show_measure_numbers: bool | None = None,
    measure_number_mode=None,
    initial_measure_number: int | None = 1,
    layout: A4LayoutOptions | None = None,
) -> list[RenderedA4FilePage]:
    return render_scores_a4_page_results_to_files(
        scores,
        output_path,
        title=title,
        show_measure_numbers=show_measure_numbers,
        measure_number_mode=measure_number_mode,
        initial_measure_number=initial_measure_number,
        layout=layout,
    )


def render_scores_a4_page_results_to_files(
    scores: list[JianpuScore],
    output_path: Path,
    *,
    title: str | None = None,
    show_measure_numbers: bool | None = None,
    measure_number_mode=None,
    initial_measure_number: int | None = 1,
    layout: A4LayoutOptions | None = None,
    playback_group_offset: int = 0,
    playback_tick_offset: int = 0,
    show_title: bool = True,
    page_index_offset: int = 0,
) -> list[RenderedA4FilePage]:
    options = RenderOptions(
        title=title or (scores[0].title if scores else None),
        show_measure_numbers=show_measure_numbers is not False,
        measure_number_mode=measure_number_mode
        or ("none" if show_measure_numbers is False else "all"),
        initial_measure_number=initial_measure_number,
    )
    layout = layout or A4LayoutOptions()
    renderer = _a4_renderer(options, layout)
    pages = renderer.render_scores(
        scores,
        title=options.title,
        show_measure_numbers=options.show_measure_numbers,
        measure_number_mode=options.measure_number_mode,
        playback_group_offset=playback_group_offset,
        playback_tick_offset=playback_tick_offset,
        show_title=show_title,
        page_index_offset=page_index_offset,
    )
    paths = renderer.write_pages(pages, output_path)
    return [
        RenderedA4FilePage(
            path=path,
            measure_ranges=_ranges(page.measure_ranges),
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
    show_measure_numbers: bool | None = None,
    measure_number_mode=None,
    initial_measure_number: int | None = 1,
) -> Path:
    svg = render_jianpu_svg(
        input_path.read_text(encoding="utf-8"),
        RenderOptions(
            title=title,
            show_measure_numbers=show_measure_numbers is not False,
            measure_number_mode=measure_number_mode or "all",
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
    show_measure_numbers: bool | None = None,
    measure_number_mode=None,
    initial_measure_number: int | None = 1,
) -> Path:
    svg = render_jianpu_page_svg(
        input_path.read_text(encoding="utf-8"),
        page_width=page_width,
        page_height=page_height,
        title=title,
        options=RenderOptions(
            title=title,
            show_measure_numbers=show_measure_numbers is not False,
            measure_number_mode=measure_number_mode or "all",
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
    show_measure_numbers: bool | None = None,
    measure_number_mode=None,
    initial_measure_number: int | None = 1,
) -> Path:
    svg = render_score_svg(
        score,
        RenderOptions(
            title=title or score.title,
            show_measure_numbers=show_measure_numbers is not False,
            measure_number_mode=measure_number_mode or "all",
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
    show_measure_numbers: bool | None = None,
    measure_number_mode=None,
    initial_measure_number: int | None = 1,
) -> Path:
    svg = render_score_page_svg(
        score,
        page_width=page_width,
        page_height=page_height,
        options=RenderOptions(
            title=title or score.title,
            show_measure_numbers=show_measure_numbers is not False,
            measure_number_mode=measure_number_mode or "all",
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
    show_measure_numbers: bool | None = None,
    measure_number_mode=None,
    initial_measure_number: int | None = 1,
) -> Path:
    """多声部版本，与 render_score_file_to_svg 对应。"""
    first = scores[0] if scores else JianpuScore()
    svg = render_scores_svg(
        scores,
        RenderOptions(
            title=title or first.title,
            show_measure_numbers=show_measure_numbers is not False,
            measure_number_mode=measure_number_mode or "all",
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
    show_measure_numbers: bool | None = None,
    measure_number_mode=None,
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
            show_measure_numbers=show_measure_numbers is not False,
            measure_number_mode=measure_number_mode or "all",
            initial_measure_number=initial_measure_number,
        ),
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(svg, encoding="utf-8")
    return output_path


def _style_from_options(
    options: RenderOptions,
    *,
    page_width: float = A4_PAGE_WIDTH,
    page_height: float = A4_PAGE_HEIGHT,
) -> PublicationStyle:
    base = PublicationStyle(
        page_width=float(page_width), page_height=float(page_height)
    )
    margin = max(8.0, float(options.margin))
    return replace(
        base,
        margin_left=margin if page_width != A4_PAGE_WIDTH else base.margin_left,
        margin_right=margin if page_width != A4_PAGE_WIDTH else base.margin_right,
        note_size=options.note_font_size,
        accidental_size=options.accidental_font_size,
        lyric_size=options.lyric_font_size,
        minimum_measure_width=float(options.min_measure_width),
        minimum_event_gap=float(options.note_min_gap),
        font_family=options.font_family,
        break_beams_at_beat=options.break_beams_at_beat,
    )


def _a4_renderer(
    options: RenderOptions, layout: A4LayoutOptions
) -> PublicationRenderer:
    scale = layout.content_scale
    base = _style_from_options(options)

    def page_units(mm: float) -> float:
        return mm * A4_UNITS_PER_MM / scale

    def fixed_gap(ratio: float) -> float:
        # A 25-point adjustment adds one millimetre at any page scale.
        return page_units(4.0 * ratio)

    def pixels_in_page_units(pixels: float) -> float:
        return page_units(pixels / CSS_PX_PER_MM)

    def use_pixels(pixels: float | None, legacy_gap: float) -> float:
        return legacy_gap if pixels is None else pixels_in_page_units(pixels)

    fixed_layout = bool(layout.measures_per_system)
    # Higher fixed-column modes intentionally use a tighter horizontal grid.
    # Note glyphs and vertical rhythm keep their configured size; only spacing
    # contracts, and hard ink bounds still decide whether a row may contain 8 bars.
    density_gap_scale = {
        6: 0.85,
        7: 0.70,
        8: 0.40,
    }.get(layout.measures_per_system, 1.0)

    style = replace(
        base,
        page_width=base.page_width / scale,
        page_height=base.page_height / scale,
        margin_top=page_units(layout.margin_top_mm),
        margin_bottom=page_units(layout.margin_bottom_mm),
        margin_left=page_units(layout.margin_left_mm),
        margin_right=page_units(layout.margin_right_mm),
        header_system_gap=page_units(layout.header_gap_mm),
        footer_clearance=page_units(layout.footer_protection_mm),
        system_gap=use_pixels(
            layout.system_gap_px,
            fixed_gap(layout.system_gap_scale)
            if fixed_layout
            else base.system_gap * layout.system_gap_scale,
        ),
        short_note_gap_scale=layout.short_note_gap_scale * density_gap_scale,
        uniform_short_note_gap_scale=DEFAULT_SHORT_NOTE_GAP_PERCENT
        / 100
        * density_gap_scale,
        beat_boundary_gap=base.beat_boundary_gap * density_gap_scale,
        automatic_beat_gap_scale=layout.beat_gap_scale,
        fixed_beat_gap_ratio=layout.beat_gap_scale / 2.0,
        break_beams_at_beat=layout.break_beams_at_beat,
        balance_systems=layout.balance_systems,
        measures_per_system=layout.measures_per_system,
        note_size=base.note_size * layout.note_size_scale,
        accidental_size=base.accidental_size * layout.note_size_scale,
        octave_dot_radius=base.octave_dot_radius * layout.note_size_scale,
        rhythm_dot_radius=base.rhythm_dot_radius * layout.note_size_scale,
        staccato_radius=base.staccato_radius * layout.note_size_scale,
        chord_gap=base.chord_gap * layout.note_size_scale,
        chord_layer_gap=base.chord_layer_gap * layout.note_size_scale,
        event_clearance=base.event_clearance * layout.note_size_scale,
        accidental_clearance=base.accidental_clearance * layout.note_size_scale,
        minimum_event_gap=base.minimum_event_gap
        * layout.note_size_scale
        * density_gap_scale,
        spacing_increment=base.spacing_increment
        * layout.note_size_scale
        * density_gap_scale,
        minimum_measure_width=base.minimum_measure_width * density_gap_scale,
        barline_gutter=base.barline_gutter * density_gap_scale,
        rhythm_line_gap=base.rhythm_line_gap * layout.note_size_scale,
        rhythm_line_stroke_width=base.rhythm_line_stroke_width * layout.note_size_scale,
        rhythm_line_side_extent=base.rhythm_line_side_extent * layout.note_size_scale,
        rhythm_line_break_segment_extent=base.rhythm_line_break_segment_extent
        * layout.note_size_scale,
        rhythm_line_level_step=base.rhythm_line_level_step * layout.note_size_scale,
        beam_hook_length=base.beam_hook_length * layout.note_size_scale,
        duration_mark_offset=base.duration_mark_offset * layout.note_size_scale,
        rhythm_dot_step=base.rhythm_dot_step * layout.note_size_scale,
        extension_line_step=base.extension_line_step * layout.note_size_scale,
        extension_line_length=base.extension_line_length * layout.note_size_scale,
        stroke_width=base.stroke_width * layout.note_size_scale,
        lyric_size=base.lyric_size * layout.lyric_size_scale,
        title_size=base.title_size * layout.title_size_scale,
        title_block_height=base.title_block_height
        + max(0.0, base.title_size * (layout.title_size_scale - 1.0)),
        annotation_size=base.annotation_size * layout.annotation_size_scale,
        measure_number_size=base.measure_number_size * layout.annotation_size_scale,
        part_gap=use_pixels(
            layout.part_gap_px,
            fixed_gap(layout.part_gap_scale)
            if fixed_layout
            else base.part_gap * layout.part_gap_scale,
        ),
        voice_row_gap=use_pixels(
            layout.voice_gap_px,
            fixed_gap(layout.voice_gap_scale - 0.5)
            if fixed_layout
            else base.voice_row_gap * layout.voice_gap_scale,
        ),
        part_gap_is_absolute=layout.part_gap_px is not None,
        voice_gap_is_absolute=layout.voice_gap_px is not None,
        lyric_baseline_clearance=(
            None if layout.lyric_note_gap_px is None else base.text_lane_clearance
        ),
        lyric_verse_gap=(
            None
            if layout.lyric_line_gap_px is None
            else pixels_in_page_units(layout.lyric_line_gap_px)
        ),
        text_lane_gap=base.text_lane_gap * layout.lyric_line_gap_scale,
        lyric_clearance=use_pixels(
            layout.lyric_note_gap_px, base.lyric_clearance * layout.lyric_note_gap_scale
        ),
        text_lyric_clearance=use_pixels(
            layout.lyric_note_gap_px,
            base.text_lyric_clearance * layout.lyric_note_gap_scale,
        ),
        text_lane_clearance=base.text_lane_clearance * layout.lyric_note_gap_scale,
    )
    if style.content_width < 100:
        raise RenderError("左右页边距过大，未给谱面保留足够宽度")
    if style.page_height - style.margin_top - style.margin_bottom < 100:
        raise RenderError("上下页边距过大，未给谱面保留足够高度")
    return PublicationRenderer(
        style,
        coordinate_scale=scale,
        layout_key=layout.key,
    )


def _public_page(page: PublicationPage) -> RenderedA4Page:
    return RenderedA4Page(
        svg=page.svg,
        measure_ranges=_ranges(page.measure_ranges),
        note_index_start=page.note_index_start,
        note_index_end=page.note_index_end,
        note_group_start=page.note_group_start,
        note_group_end=page.note_group_end,
        playback_start_tick=page.playback_start_tick,
        playback_end_tick=page.playback_end_tick,
        layout_key=page.scene.layout_key,
    )


def _ranges(ranges: list[MeasureRange]) -> list[A4MeasureRange]:
    return [
        A4MeasureRange(
            item.source_page_index, item.start_measure_number, item.end_measure_number
        )
        for item in ranges
    ]
