"""把毫米、像素和百分比换算到统一的谱面坐标系。缩放只在此处应用一次。"""

from __future__ import annotations

from dataclasses import replace

from ...models.common.errors import RenderError
from ...models.render.layout import (
    A4_UNITS_PER_MM,
    BASE_CONTENT_SCALE_PERCENT,
    CSS_PX_PER_MM,
    DEFAULT_SHORT_NOTE_GAP_PERCENT,
)
from .engraving.fonts import note_font_profile
from .engraving.renderer import PublicationRenderer
from .engraving.style import PublicationStyle
from .options import A4LayoutOptions, RenderOptions
from .publication_pages import A4_PAGE_HEIGHT, A4_PAGE_WIDTH


def _style_from_options(
    options: RenderOptions,
    *,
    page_width: float = A4_PAGE_WIDTH,
    page_height: float = A4_PAGE_HEIGHT,
) -> PublicationStyle:
    base = PublicationStyle(
        page_width=float(page_width), page_height=float(page_height)
    )
    face, weight, width_scale = note_font_profile(
        options.note_font, options.note_weight
    )
    margin = max(8.0, float(options.margin))
    return replace(
        base,
        margin_left=margin if page_width != A4_PAGE_WIDTH else base.margin_left,
        margin_right=margin if page_width != A4_PAGE_WIDTH else base.margin_right,
        note_size=options.note_font_size,
        note_font_face=face,
        note_font_weight=weight,
        note_width_scale=width_scale,
        accidental_size=options.accidental_font_size,
        lyric_size=options.lyric_font_size,
        minimum_measure_width=float(options.min_measure_width),
        minimum_event_gap=float(options.note_min_gap),
        font_family=options.font_family,
        break_beams_at_beat=options.break_beams_at_beat,
    )


def _base_units(mm: float) -> float:
    # 谱内距离按 100% 的基准换算，最终与文字、线条共同经过一次 SVG 缩放。
    return mm * A4_UNITS_PER_MM / (BASE_CONTENT_SCALE_PERCENT / 100)


def _fixed_gap(ratio: float) -> float:
    return _base_units(4.0 * ratio)


def _pixels_in_page_units(pixels: float) -> float:
    return _base_units(pixels / CSS_PX_PER_MM)


def _use_pixels(pixels: float | None, calculated_gap: float) -> float:
    return calculated_gap if pixels is None else _pixels_in_page_units(pixels)


def _density_scale(layout: A4LayoutOptions) -> float:
    # Higher fixed-column modes intentionally use a tighter horizontal grid.
    # Note glyphs and vertical rhythm keep their configured size; only spacing
    # contracts, and hard ink bounds still decide whether a row may contain 8 bars.
    return {
        6: 0.85,
        7: 0.70,
        8: 0.40,
    }.get(layout.measures_per_system, 1.0)


def _a4_renderer(
    options: RenderOptions, layout: A4LayoutOptions
) -> PublicationRenderer:
    scale = layout.content_scale
    base = _style_from_options(
        replace(options, note_font=layout.note_font, note_weight=layout.note_weight)
    )

    def page_units(mm: float) -> float:
        return mm * A4_UNITS_PER_MM / scale

    fixed_layout = bool(layout.measures_per_system)
    density_gap_scale = _density_scale(layout)
    style = replace(
        base,
        page_width=base.page_width / scale,
        page_height=base.page_height / scale,
        margin_top=page_units(layout.margin_top_mm),
        margin_bottom=page_units(layout.margin_bottom_mm),
        margin_left=page_units(layout.margin_left_mm),
        margin_right=page_units(layout.margin_right_mm),
        header_system_gap=_base_units(layout.header_gap_mm),
        footer_clearance=page_units(layout.footer_protection_mm),
        system_gap=_use_pixels(
            layout.system_gap_px,
            _fixed_gap(layout.system_gap_scale)
            if fixed_layout
            else base.system_gap * layout.system_gap_scale,
        ),
        system_gap_is_absolute=layout.system_gap_px is not None,
        short_note_gap_scale=layout.short_note_gap_scale * density_gap_scale,
        uniform_short_note_gap_scale=DEFAULT_SHORT_NOTE_GAP_PERCENT
        / 100
        * density_gap_scale,
        beat_boundary_gap=base.beat_boundary_gap * density_gap_scale,
        automatic_beat_gap_scale=layout.beat_gap_scale,
        fixed_beat_gap_ratio=layout.beat_gap_scale / 2.0,
        break_beams_at_beat=layout.break_beams_at_beat,
        balance_systems=layout.balance_systems,
        page_fill_ratio=layout.page_fill_percent / 100
        if layout.balance_systems
        else 0.0,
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
        part_gap=_use_pixels(
            layout.part_gap_px,
            _fixed_gap(layout.part_gap_scale)
            if fixed_layout
            else base.part_gap * layout.part_gap_scale,
        ),
        voice_row_gap=_use_pixels(
            layout.voice_gap_px,
            _fixed_gap(layout.voice_gap_scale - 0.5)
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
            else _pixels_in_page_units(layout.lyric_line_gap_px)
        ),
        text_lane_gap=base.text_lane_gap * layout.lyric_line_gap_scale,
        lyric_clearance=_use_pixels(
            layout.lyric_note_gap_px, base.lyric_clearance * layout.lyric_note_gap_scale
        ),
        text_lyric_clearance=_use_pixels(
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
