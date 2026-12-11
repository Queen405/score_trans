from __future__ import annotations

import copy
import json
import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field, replace
from fractions import Fraction
from pathlib import Path
from typing import Any, Literal

from ....config.settings import MIDI_TICKS_PER_BEAT
from ....domain.endings import (
    MAX_NOTATION_ENDING_MEASURES,
    EndingSpan,
    ending_display_label,
    ending_spans,
)
from ....domain.playback_timeline import (
    measure_boundaries,
    score_parts,
    to_tick,
    score_onset_groups,
    event_onsets,
)
from ....domain.jianpu_tokens import is_notatable_duration
from ....domain.pitch_spelling import jianpu_pitch_to_written
from ....domain.voices import (
    LaneKey,
    events_are_polyphonic,
    group_event_lanes,
    is_grand_staff_name,
    lane_key,
    split_staff_name,
)
from ....models.common.errors import RenderError
from ....models.common.types import InstrumentProfile, MeasureNumberMode
from ....models.render.layout import PUBLICATION_ENGINE_VERSION
from ....models.score import (
    DEFAULT_TEMPO,
    Event,
    JianpuPitch,
    JianpuScore,
    Measure,
    TextBlock,
    TupletSpan,
)
from .arc_geometry import TIE_BOW_RISE_RATIO, note_arc
from .fonts import (
    FontFace,
    font_registry,
    publication_text_font,
    publication_text_weight,
)
from .incremental import (
    RenderPlanCache,
    RowDraw,
    clone_nodes,
    layout_signature,
    page_signature,
    row_signature,
    spacing_signature,
)
from .geometry import (
    MarkLayout,
    arc_endpoint_inset,
    PitchLayout,
    _accidental_glyph,
    _accidental_text,
    _duration_extension_count,
    _duration_extension_start,
    dynamic_layout,
    _is_dotted_quarter_rest,
    _rhythm_line_count,
    _rhythm_line_gap,
    mark_layouts,
    measure_event_ink,
    lyric_text_box,
    pitch_layouts,
    duration_dot_boxes,
    duration_extension_y,
    measure_event_layout,
    note_attachment_top,
    VisualPart,
    InkBox,
    grace_layout,
    slur_attachment_top,
)
from .rhythm import beat_group_boundaries
from .spacing import (
    MeasureSpacing,
    SpacingItem,
    SpacingLane,
    measure_spacing,
)
from .mark_graphics import build_mark_graphic, mark_graphic_box
from .qa import check_scene_geometry
from .scene import BBox, MeasureBox, PublicationScene, SceneNode
from .style import NOTATION_DOT_SCALE, NOTATION_STROKE_SCALE, PublicationStyle
from .svg_backend import scene_to_svg
from .wave_outlines import trill_tail_path


_PitchOverrides = dict[tuple[LaneKey, Fraction], tuple[PitchLayout, ...]]
_MEASURE_ATTRIBUTE_INSET = 8.0
# jpFun proportions, in units of the thin barline stroke.
_BARLINE_THICK_RATIO = 2.6
_BARLINE_GAP_RATIO = 1.8
_REPEAT_DOT_RADIUS_RATIO = 0.8
_REPEAT_START_DOT_OFFSET = 6.7
_REPEAT_END_DOT_OFFSET = 7.5
_SPANNER_STROKE = 1.8 * NOTATION_STROKE_SCALE
_TUPLET_STROKE = 1.4 * NOTATION_STROKE_SCALE
_TUPLET_NUMBER_SHEAR = -0.2
_STAFF_BRACKET_HOOK_RISE = 0.83
_STAFF_BRACKET_HOOK_WIDTH = 2.83
_STAFF_BRACKET_CONNECTOR_INSET = 0.67
_STAFF_BRACE_WIDTH = 0.35
_STAFF_BRACE_GAP = 0.12


@dataclass(slots=True)
class MeasureRange:
    source_page_index: int
    start_measure_number: int | None
    end_measure_number: int | None


@dataclass(slots=True)
class PublicationPage:
    svg: str
    scene: PublicationScene
    measure_ranges: list[MeasureRange]
    note_index_start: int | None = None
    note_index_end: int | None = None
    note_group_start: int | None = None
    note_group_end: int | None = None
    playback_start_tick: int | None = None
    playback_end_tick: int | None = None


@dataclass(slots=True)
class _Cell:
    index: int
    measures: list[Measure | None]
    width: float
    forced_system: bool = False
    forced_page: bool = False
    minimum_width: float = 0.0
    spacing: MeasureSpacing | None = None
    attributes: dict[int, tuple[str, ...]] = field(default_factory=dict)
    tempo_change: bool = False
    edge_left: float = 0.0
    edge_right: float = 0.0
    collapsed_before: int = 0

    @property
    def source_index(self) -> int:
        return self.index + self.collapsed_before


@dataclass(slots=True)
class _PartLayout:
    offset: float = 0.0
    lanes: dict[LaneKey, float] = field(default_factory=dict)
    bar_top: float = 14.0
    bar_bottom: float = 69.0
    height: float = 92.0
    text_offset: float = 0.0
    top_ink: float = 14.0
    ending_bracket_offset: float = 22.0
    repeat_number_baselines: dict[int, float] = field(default_factory=dict)
    attributes: dict[int, tuple[tuple[str, float], ...]] = field(default_factory=dict)
    pitch_overrides: dict[int, _PitchOverrides] = field(default_factory=dict)
    name: _PartLabel | None = None
    end_bar_sections: tuple[tuple[float, float], ...] = ()
    ordinary_bar_span: tuple[float, float] | None = None


@dataclass(frozen=True, slots=True)
class _PartLabel:
    text: str
    size: float
    above: tuple[tuple[str, float], ...] = ()
    above_left: float = 0.0


@dataclass(frozen=True, slots=True)
class _SystemVerticalMetrics:
    """Vertical envelope around the first part's primary note baseline."""

    baseline_offset: float
    above: float
    below: float


@dataclass(frozen=True, slots=True)
class _PageHeaders:
    first: tuple[SceneNode, ...] = ()
    continuation: tuple[SceneNode, ...] = ()


@dataclass(slots=True)
class _System:
    cells: list[_Cell]
    widths: list[float]
    height: float
    force_page_before: bool = False
    parts: list[_PartLayout] = field(default_factory=list)
    top_reserve: float = 0.0
    vertical: _SystemVerticalMetrics | None = None
    continuing_spanners: set[tuple[int, str]] = field(default_factory=set)


@dataclass(slots=True)
class _Anchor:
    x: float
    y: float
    bbox: BBox
    event: Event
    continuation_start: bool = False
    notation_boxes: tuple[BBox, ...] = ()
    attachment_top: float | None = None
    pitch_rows: tuple[PitchLayout, ...] | None = None
    onset: Fraction | None = None
    tie_end: Fraction | None = None
    key: str = "C"


@dataclass(slots=True)
class _TupletGroup:
    id: str
    anchors: list[_Anchor]
    start: int
    stop: int
    left: float
    right: float
    top: float
    count: int
    layer: int = 0
    y: float = 0.0


@dataclass(frozen=True, slots=True)
class SpanLayout:
    kind: str
    bbox: BBox
    source_ids: tuple[str, ...] = ()
    continuation: Literal["none", "start", "end"] = "none"
    allow_overlap: bool = False


@dataclass(frozen=True, slots=True)
class TextLayout:
    text: str
    bbox: BBox
    role: str
    lane_index: int
    font_size: float
    source_ids: tuple[str, ...] = ()


@dataclass(slots=True)
class _LaneSpanners:
    """单条声线的未闭合 spanner（tie/slur/slide）。"""

    tie: _Anchor | None = None
    slur: _Anchor | None = None
    slide: _Anchor | None = None
    trill: _Anchor | None = None


@dataclass(slots=True)
class _OpenSpanners:
    """每个声部一份；内部按声线（lane 序号）隔离，避免复调小节内跨声线串线。"""

    lanes: dict[LaneKey, _LaneSpanners] = field(default_factory=dict)
    continuations: set[tuple[LaneKey, str]] = field(default_factory=set)
    row_tops: dict[LaneKey, float] = field(default_factory=dict)

    def lane(self, index: LaneKey) -> _LaneSpanners:
        return self.lanes.setdefault(index, _LaneSpanners())


class PublicationRenderer:
    """Constraint-based, deterministic jianpu renderer.

    The implementation deliberately consumes ``JianpuScore`` directly.  No
    legacy token-layout or drawing helper is imported by this module.
    """

    engine_version = PUBLICATION_ENGINE_VERSION

    def __init__(
        self,
        style: PublicationStyle | None = None,
        *,
        coordinate_scale: float = 1.0,
        layout_key: str = "",
    ) -> None:
        self.style = style or PublicationStyle()
        self.coordinate_scale = coordinate_scale
        self.layout_key = layout_key

    def render_scores(
        self,
        scores: list[JianpuScore],
        *,
        title: str | None = None,
        show_measure_numbers: bool = True,
        measure_number_mode: MeasureNumberMode = "all",
        page_width: float | None = None,
        page_height: float | None = None,
        initial_measure_number: int | None = None,
        playback_group_offset: int = 0,
        playback_tick_offset: int = 0,
        show_title: bool = True,
        show_page_number: bool = True,
        page_index_offset: int = 0,
        fit_content_height: bool = False,
        verify_geometry: bool = True,
        plan_cache: RenderPlanCache | None = None,
        out_cache: RenderPlanCache | None = None,
    ) -> list[PublicationPage]:
        style = self._style_for_page(page_width, page_height)
        parts = _normalize_parts(scores)
        if initial_measure_number is not None:
            _assign_display_measure_numbers(parts, initial_measure_number)
        if not parts:
            parts = [[JianpuScore(title=title)]]
        style = _document_chord_layer_style(parts, style)
        score0 = parts[0][0] if parts and parts[0] else JianpuScore()
        document_title = title or score0.title or ""
        first_header = show_title and page_index_offset == 0
        original_header_height = style.first_system_header_height
        headers, style = _plan_page_headers(
            style, document_title, score0, show_title=show_title
        )
        part_groups = _part_groups(parts)
        brace_groups = _staff_brace_groups(parts, part_groups)
        cells = _build_cells(
            parts,
            style,
            spacing_cache=plan_cache if plan_cache is not None else out_cache,
            has_brace=bool(brace_groups),
        )
        playback_groups = {
            cell_index: {
                onset: group + playback_group_offset for onset, group in groups.items()
            }
            for cell_index, groups in _playback_group_map(cells).items()
        }
        boundaries = measure_boundaries([cell.measures for cell in cells])
        # 跳房子跨度按声部在全局 cell 序列上预算，绘制时按系统切片（跨系统自动续接）。
        part_count = max(1, len(parts))
        part_names = {
            start: split_staff_name(_part_name(parts, start))[0].strip()
            for start, _ in part_groups
            if part_count > 1 or any(score.part_name for score in parts[start])
        }
        ending_spans_by_part = [
            ending_spans(
                [
                    cell.measures[part_index]
                    if part_index < len(cell.measures)
                    else None
                    for cell in cells
                ],
                max_measures=MAX_NOTATION_ENDING_MEASURES,
            )
            for part_index in range(part_count)
        ]
        systems = _break_systems(
            cells,
            style,
            len(parts),
            part_groups=part_groups,
            brace_starts=tuple(start for start, _ in sorted(brace_groups)),
            part_names=part_names,
            ending_spans_by_part=ending_spans_by_part,
            show_measure_numbers=show_measure_numbers,
            layout_cache=plan_cache if plan_cache is not None else out_cache,
        )
        fixed_layout = bool(style.measures_per_system)
        if systems and first_header and not fit_content_height:
            first_system = systems[0]
            first_height = (
                _fixed_systems_height(
                    [first_system], style, _minimum_system_pitch(style)
                )
                if fixed_layout
                else first_system.height
            )
            if (
                style.first_system_header_height > original_header_height + 1e-6
                and style.margin_top + style.first_system_header_height + first_height
                > _pagination_bottom(style) + 1e-6
            ):
                raise RenderError(
                    "标题和首个谱行无法放在同一页，请缩小标题字号或增加可用页面高度"
                )
        if fit_content_height:
            footer_height = style.page_height - _pagination_bottom(style)
            if fixed_layout:
                content_height = _fixed_systems_height(
                    systems, style, _minimum_system_pitch(style)
                )
            else:
                content_height = sum(system.height for system in systems)
                content_height += max(0, len(systems) - 1) * style.system_clearance
            header_height = (
                style.first_system_header_height
                if first_header
                else style.continuation_system_header_height
            )
            style = replace(
                style,
                page_height=max(
                    style.page_height,
                    style.margin_top + header_height + content_height + footer_height,
                ),
            )
        fixed_pitch = None
        if fixed_layout:
            fixed_pitch, pages = _solve_fixed_pagination(
                systems, style, show_title=first_header
            )
        else:
            pages = _paginate(systems, style, show_title=first_header)
        next_note_index = 0
        document_spanners = [_OpenSpanners() for _ in range(max(1, len(parts)))]
        result: list[PublicationPage] = []
        for page_index, page_systems in enumerate(pages or [[]]):
            scene = PublicationScene(
                style.page_width * self.coordinate_scale,
                style.page_height * self.coordinate_scale,
                page_index,
                coordinate_scale=self.coordinate_scale,
                layout_key=self.layout_key,
            )
            if self.layout_key:
                scene.layout_bottom_limits = _pagination_limits(style)
                if page_systems:
                    first_system_top = _page_system_top(
                        style, first_page=page_index == 0 and first_header
                    )
                    scene.layout_header_gap = (
                        first_system_top - style.header_system_gap,
                        first_system_top,
                    )
                scene.layout_features = _page_layout_features(
                    page_systems, fixed_layout=fixed_layout
                )
            _page_chrome(
                scene,
                style,
                headers,
                page_index + page_index_offset,
                show_page_number=show_page_number,
            )
            note_start = next_note_index
            page_count = len(pages or [[]])
            system_origins, _ = _page_system_positions(
                page_systems,
                style,
                page_index=page_index,
                page_count=page_count,
                show_title=first_header,
                fixed_pitch=fixed_pitch,
                fit_content_height=fit_content_height,
            )
            page_ranges: list[MeasureRange] = []
            page_cells = [cell for system in page_systems for cell in system.cells]
            page_row_signatures: list[str] = []
            scene.playback_start_tick = (
                (
                    playback_tick_offset
                    + to_tick(boundaries[page_cells[0].index], MIDI_TICKS_PER_BEAT)
                )
                if page_cells
                else None
            )
            scene.playback_end_tick = (
                (
                    playback_tick_offset
                    + to_tick(boundaries[page_cells[-1].index + 1], MIDI_TICKS_PER_BEAT)
                )
                if page_cells
                else None
            )
            scene.playback_ppq = MIDI_TICKS_PER_BEAT
            page_groups = [
                group
                for system in page_systems
                for cell in system.cells
                for group in playback_groups.get(cell.index, {}).values()
            ]
            for system_index, (system, system_y) in enumerate(
                zip(page_systems, system_origins, strict=True)
            ):
                draw_y = system_y + system.top_reserve
                row_cells = tuple(cell.index for cell in system.cells)
                signature = row_signature(
                    measures=[m for cell in system.cells for m in cell.measures],
                    widths=tuple(system.widths),
                    height=system.height,
                    top_reserve=system.top_reserve,
                    parts=[
                        (
                            p.offset,
                            p.height,
                            p.bar_top,
                            p.bar_bottom,
                            len(p.lanes),
                            p.end_bar_sections,
                            p.ordinary_bar_span,
                            p.attributes,
                            p.repeat_number_baselines,
                            p.name,
                        )
                        for p in system.parts
                    ],
                    draw_y=draw_y,
                    note_index_in=next_note_index,
                    spanners=document_spanners,
                    flags={
                        "show_measure_numbers": show_measure_numbers,
                        "measure_number_mode": measure_number_mode,
                        "first_system_on_page": system_index == 0,
                        "show_part_names": page_index == 0 and system_index == 0,
                        "playback_tick_offset": playback_tick_offset,
                        "part_groups": part_groups,
                        "staff_brace_groups": sorted(brace_groups),
                    },
                    part_profiles=[
                        parts[i][0].instrument_profile
                        for i in range(len(parts))
                        if parts[i]
                    ],
                    ending_spans=ending_spans_by_part,
                    playback_slice=(
                        [playback_groups.get(i) for i in row_cells],
                        [boundaries[i] for i in row_cells if i < len(boundaries)],
                        [cell.source_index for cell in system.cells],
                    ),
                )
                node_start = len(scene.nodes)
                box_start = len(scene.measure_boxes)
                page_row_signatures.append(signature)
                cached = plan_cache.get(signature) if plan_cache is not None else None
                if cached is not None:
                    scene.nodes.extend(clone_nodes(cached.nodes))
                    scene.measure_boxes.extend(cached.boxes)
                    next_note_index = cached.note_index_out
                    document_spanners = [
                        copy.deepcopy(state) for state in cached.spanners_out
                    ]
                else:
                    next_note_index = self._draw_system(
                        scene,
                        style,
                        system,
                        parts,
                        draw_y,
                        next_note_index,
                        part_groups=part_groups,
                        brace_groups=brace_groups,
                        show_measure_numbers=show_measure_numbers,
                        measure_number_mode=measure_number_mode,
                        first_system_on_page=system_index == 0,
                        show_part_names=page_index == 0 and system_index == 0,
                        spanners=document_spanners,
                        ending_spans=ending_spans_by_part,
                        playback_groups=playback_groups,
                        playback_boundaries=boundaries,
                        playback_tick_offset=playback_tick_offset,
                    )
                    if out_cache is not None:
                        out_cache.put(
                            signature,
                            RowDraw(
                                nodes=clone_nodes(scene.nodes[node_start:]),
                                boxes=list(scene.measure_boxes[box_start:]),
                                note_index_out=next_note_index,
                                spanners_out=[
                                    copy.deepcopy(state) for state in document_spanners
                                ],
                            ),
                        )
                _append_ranges(page_ranges, system.cells)
            note_end = next_note_index - 1 if next_note_index > note_start else None
            scene.note_index_start = note_start if note_end is not None else None
            scene.note_index_end = note_end
            # Geometry QA is pure diagnostics: it feeds scene.geometry_issues
            # (and the render-map sidecar) but never the SVG. Interactive edit
            # previews skip it; export and save keep it.
            if verify_geometry:
                check_scene_geometry(scene, style)
            # A page whose rows were all reused is byte-identical to the cached
            # one, so its SVG can be reused instead of re-serialised.
            page_key = page_signature(
                parts=(
                    page_index + page_index_offset,
                    page_count,
                    headers,
                    show_page_number,
                    style.page_width,
                    style.page_height,
                    tuple(page_row_signatures),
                )
            )
            page_svg = (
                plan_cache.get_page_svg(page_key) if plan_cache is not None else None
            )
            if page_svg is None:
                page_svg = scene_to_svg(scene, style)
                if out_cache is not None:
                    out_cache.put_page_svg(page_key, page_svg)
            result.append(
                PublicationPage(
                    svg=page_svg,
                    scene=scene,
                    measure_ranges=page_ranges,
                    note_index_start=scene.note_index_start,
                    note_index_end=scene.note_index_end,
                    note_group_start=min(page_groups) if page_groups else None,
                    note_group_end=max(page_groups) if page_groups else None,
                    playback_start_tick=scene.playback_start_tick,
                    playback_end_tick=scene.playback_end_tick,
                )
            )
        return result

    def write_pages(
        self,
        pages: list[PublicationPage],
        output_path: Path,
    ) -> list[Path]:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        paths: list[Path] = []
        for index, page in enumerate(pages):
            path = (
                output_path
                if len(pages) == 1
                else output_path.with_name(
                    f"{output_path.stem}_p{index + 1}{output_path.suffix or '.svg'}"
                )
            )
            path.write_text(page.svg, encoding="utf-8")
            map_path = path.with_suffix(".render-map.json")
            map_path.write_text(
                json.dumps(
                    page.scene.render_map_payload(),
                    ensure_ascii=False,
                    separators=(",", ":"),
                ),
                encoding="utf-8",
            )
            paths.append(path)
        return paths

    def _style_for_page(
        self, page_width: float | None, page_height: float | None
    ) -> PublicationStyle:
        if page_width is None and page_height is None:
            return self.style
        from dataclasses import replace

        return replace(
            self.style,
            page_width=max(1.0, float(page_width or self.style.page_width)),
            page_height=max(1.0, float(page_height or self.style.page_height)),
        )

    def _draw_system(
        self,
        scene: PublicationScene,
        style: PublicationStyle,
        system: _System,
        parts: list[list[JianpuScore]],
        y: float,
        note_index: int,
        *,
        part_groups: list[tuple[int, int]],
        brace_groups: set[tuple[int, int]],
        show_measure_numbers: bool,
        measure_number_mode: MeasureNumberMode,
        first_system_on_page: bool,
        show_part_names: bool,
        spanners: list[_OpenSpanners],
        ending_spans: list[list[EndingSpan]] | None = None,
        playback_groups: dict[int, dict[Fraction, int]] | None = None,
        playback_boundaries: list[Fraction] | None = None,
        playback_tick_offset: int = 0,
    ) -> int:
        x0 = style.margin_left
        part_count = max(1, len(parts))
        starts_with_repeat = bool(system.cells) and any(
            measure is not None and measure.repeat_start
            for measure in system.cells[0].measures
        )
        brackets = _bracket_groups(system.parts, part_groups)
        connected = part_count > 1 or bool(brackets)
        connector_x, stem_x, repeat_x = _opening_geometry(
            style,
            connected,
            bool(brackets),
            starts_with_repeat,
            has_brace=bool(brace_groups),
        )
        width = _staff_bracket_width(style)
        hook_rise = width * _STAFF_BRACKET_HOOK_RISE
        connector_inset = hook_rise + width * _STAFF_BRACKET_CONNECTOR_INSET
        brace_left = connector_x - _staff_brace_offset(style)

        def opening_span(part: _PartLayout) -> tuple[float, float]:
            top, bottom = (
                part.ordinary_bar_span
                if not starts_with_repeat and part.ordinary_bar_span is not None
                else (part.bar_top, part.bar_bottom)
            )
            return y + part.offset + top, y + part.offset + bottom

        if connected:
            top = opening_span(system.parts[0])[0]
            bottom = opening_span(system.parts[-1])[1]
            brace_inset = min(
                max(2.5, style.note_size * 0.19) * 0.67, style.note_size * 0.25
            )
            if brackets and brackets[0][0] == 0 and brackets[0] not in brace_groups:
                top += connector_inset
            elif brace_groups:
                top += brace_inset
            if (
                brackets
                and brackets[-1][1] == part_count
                and brackets[-1] not in brace_groups
            ):
                bottom -= connector_inset
            elif brace_groups:
                bottom -= brace_inset
            scene.add(
                _line(
                    "system-connector",
                    connector_x,
                    top,
                    connector_x,
                    bottom,
                    style.stroke_width,
                )
            )
        hook_tip = stem_x + width * _STAFF_BRACKET_HOOK_WIDTH
        if starts_with_repeat:
            hook_tip = min(
                hook_tip,
                repeat_x - _barline_stroke(style) * _BARLINE_THICK_RATIO / 2 - 0.5,
            )
        for group_start, group_end in brackets:
            first, last = system.parts[group_start], system.parts[group_end - 1]
            top, bottom = opening_span(first)[0], opening_span(last)[1]
            if (group_start, group_end) in brace_groups:
                _draw_staff_brace(
                    scene, brace_left, top, bottom, style.note_size * _STAFF_BRACE_WIDTH
                )
                continue
            _draw_staff_bracket(
                scene, stem_x, top + hook_rise, bottom - hook_rise, width, tip=hook_tip
            )
        x = x0
        system_node_start = len(scene.nodes)
        for part_index, state in enumerate(spanners):
            staff_y = y + system.parts[part_index].offset
            _start_spanner_continuations(
                state,
                x0,
                staff_y + style.event_baseline,
                lane_offsets=system.parts[part_index].lanes,
            )
        common_shortest = _system_common_shortest_duration(system.cells)
        tuplet_lanes: dict[tuple[int, LaneKey | None], list[list[_Anchor]]] = {}
        for cell_index, (cell, width) in enumerate(
            zip(system.cells, system.widths, strict=True)
        ):
            shared_positions = (
                cell.spacing.positions(
                    x + style.barline_gutter + cell.edge_left,
                    x + width - style.barline_gutter - cell.edge_right,
                )
                if cell.spacing is not None
                else _shared_cell_positions(
                    cell.measures, x, width, style, common_shortest=common_shortest
                )
            )
            cell_groups = playback_groups.get(cell.index) if playback_groups else None
            for part_index in range(part_count):
                measure = (
                    cell.measures[part_index]
                    if part_index < len(cell.measures)
                    else None
                )
                staff_y = y + system.parts[part_index].offset
                name = system.parts[part_index].name
                if show_part_names and cell_index == 0 and name is not None:
                    if name.above:
                        left = name.above_left
                        right = min(
                            style.page_width - 1.0,
                            style.page_width - style.margin_right,
                        )
                        nodes = [
                            _bounded_text(
                                "part-name"
                                if len(name.above) == 1
                                else "part-name-line",
                                x,
                                staff_y + baseline,
                                line,
                                name.size,
                                left,
                                right,
                            )
                            for line, baseline in name.above
                        ]
                        scene.add(
                            nodes[0]
                            if len(nodes) == 1
                            else SceneNode(
                                "g",
                                {"class": "part-name", "aria-label": name.text},
                                children=nodes,
                            )
                        )
                    else:
                        label_edge = (
                            brace_left
                            if any(first == part_index for first, _ in brace_groups)
                            else stem_x
                            if any(first == part_index for first, _ in brackets)
                            else connector_x
                        )
                        scene.add(
                            _text(
                                "part-name",
                                label_edge - 6.0,
                                staff_y
                                + system.parts[part_index].bar_top
                                + name.size * 0.78,
                                name.text,
                                name.size,
                                anchor="end",
                            )
                        )
                part = system.parts[part_index]
                row_end = cell_index == len(system.cells) - 1
                bar_sections = part.end_bar_sections if row_end else ()
                if measure is None:
                    for top, bottom in part.end_bar_sections or (
                        (part.bar_top, part.bar_bottom),
                    ):
                        _draw_barline(
                            scene,
                            x + width,
                            staff_y + top,
                            staff_y + bottom,
                            style,
                            kind="normal",
                            note_baseline=(
                                staff_y + style.event_baseline
                                if not part.lanes
                                else None
                            ),
                        )
                    continue
                draw_number = (
                    part_index == 0
                    and show_measure_numbers
                    and (
                        measure_number_mode == "all"
                        or (measure_number_mode == "row_start" and cell_index == 0)
                    )
                )
                previous_measure = (
                    system.cells[cell_index - 1].measures[part_index]
                    if cell_index
                    else None
                )
                next_measure = (
                    system.cells[cell_index + 1].measures[part_index]
                    if not row_end
                    else None
                )
                node_start = len(scene.nodes)
                note_index = self._draw_measure(
                    scene,
                    style,
                    measure,
                    x,
                    staff_y,
                    width,
                    note_index,
                    spanners[part_index],
                    draw_number=draw_number,
                    number_x=connector_x if cell_index == 0 and connected else x,
                    number_baseline=part.repeat_number_baselines.get(
                        cell.index, _measure_number_baseline(style)
                    ),
                    start_repeat_joined=(
                        previous_measure is not None and previous_measure.repeat_end
                    ),
                    joined_repeat_start=(
                        next_measure
                        if measure.repeat_end
                        and next_measure is not None
                        and next_measure.repeat_start
                        else None
                    ),
                    repeat_start_x=repeat_x if cell_index == 0 else None,
                    attributes=system.parts[part_index].attributes.get(cell.index, ()),
                    pitch_overrides=system.parts[part_index].pitch_overrides.get(
                        cell.index
                    ),
                    draw_tempo=part_index == 0 and cell.tempo_change,
                    draw_terminal=(
                        cell.source_index + measure.multi_rest_count
                        == len(_flatten_measures(parts[part_index]))
                    ),
                    # A following |: owns the boundary even across a system break.
                    draw_end_bar=(
                        measure.repeat_end
                        or measure.section_end
                        or cell.source_index + measure.multi_rest_count
                        >= len(_flatten_measures(parts[part_index]))
                        or not _flatten_measures(parts[part_index])[
                            cell.source_index + measure.multi_rest_count
                        ].repeat_start
                    ),
                    shared_positions=shared_positions,
                    note_groups=cell_groups,
                    playback_start=(
                        playback_boundaries[cell.index]
                        if playback_boundaries
                        else Fraction(0)
                    ),
                    playback_tick_offset=playback_tick_offset,
                    part_index=part_index,
                    part_layout=part,
                    end_bar_sections=bar_sections,
                    common_shortest=common_shortest,
                    instrument_profile=parts[part_index][0].instrument_profile,
                    tuplet_lanes=tuplet_lanes,
                )
                measure_nodes = scene.nodes[node_start:]
                for node in measure_nodes:
                    node.measure_key = f"{part_index}:{cell.source_index}"
                if measure.multi_rest_count == 1:
                    _register_measure_box(
                        scene,
                        index=cell.source_index,
                        part_index=part_index,
                        x=x,
                        width=width,
                        bar_top=staff_y + system.parts[part_index].bar_top,
                        bar_bottom=staff_y + system.parts[part_index].bar_bottom,
                        nodes=measure_nodes,
                        measure=measure,
                    )
            x += width
        for part_index, open_state in enumerate(spanners):
            staff_y = y + system.parts[part_index].offset
            _finish_spanners(
                scene,
                open_state,
                x,
                staff_y,
                style,
                ending_at=(
                    playback_boundaries[system.cells[-1].index + 1]
                    if playback_boundaries and system.cells
                    else None
                ),
            )
        self._draw_ending_brackets(scene, style, system, y, ending_spans or [])
        _draw_system_tuplets(scene, tuplet_lanes, style, system_node_start)
        return note_index

    def _draw_ending_brackets(
        self,
        scene: PublicationScene,
        style: PublicationStyle,
        system: _System,
        y: float,
        spans_by_part: list[list[EndingSpan]],
    ) -> None:
        """系统级跳房子括号：跨度在全局预算，这里按系统切片绘制。

        每个声部行各自绘制自己的房子；跨系统的跨度在边界处开口截断，
        下一系统续接并重标编号；discontinue 末端不画右竖钩。
        """
        if not spans_by_part or not system.cells:
            return
        first_index = system.cells[0].index
        last_index = system.cells[-1].index
        lefts: list[float] = []
        left = style.margin_left
        for width in system.widths:
            lefts.append(left)
            left += width
        for part_index, spans in enumerate(spans_by_part):
            if part_index >= len(system.parts):
                break
            bracket_y = (
                y
                + system.parts[part_index].offset
                - system.parts[part_index].ending_bracket_offset
            )
            for span in spans:
                if span.stop < first_index or span.start > last_index:
                    continue
                start_cell = max(span.start, first_index) - first_index
                end_cell = min(span.stop, last_index) - first_index
                line_left = lefts[start_cell] + 2
                line_right = lefts[end_cell] + system.widths[end_cell] - 2
                resumed = span.resumed or span.start < first_index

                def add_ending_line(
                    cls: str, x1: float, y1: float, x2: float, y2: float
                ) -> None:
                    width = 1.4 * NOTATION_STROKE_SCALE
                    node = _line(cls, x1, y1, x2, y2, width)
                    node.attrs.update(
                        {
                            "data-bbox": BBox(
                                min(x1, x2) - width / 2,
                                min(y1, y2) - width / 2,
                                abs(x2 - x1) + width,
                                abs(y2 - y1) + width,
                            ).as_data(),
                            "data-ending-number": span.number,
                            "data-ending-resumed": int(resumed),
                        }
                    )
                    scene.add(node)

                add_ending_line(
                    "ending-line", line_left, bracket_y, line_right, bracket_y
                )
                if span.start >= first_index and not span.resumed:
                    add_ending_line(
                        "ending-hook",
                        line_left,
                        bracket_y,
                        line_left,
                        bracket_y + style.ending_hook_depth,
                    )
                if span.stop <= last_index and not span.discontinue:
                    add_ending_line(
                        "ending-hook",
                        line_right,
                        bracket_y,
                        line_right,
                        bracket_y + style.ending_hook_depth,
                    )
                scene.add(
                    _text(
                        "annotation",
                        lefts[start_cell] + 7,
                        bracket_y - style.ending_label_gap,
                        ending_display_label(span.number),
                        style.annotation_size,
                        attrs={
                            "data-ending-number": span.number,
                            "data-ending-resumed": int(resumed),
                        },
                    )
                )

    def _draw_measure(
        self,
        scene: PublicationScene,
        style: PublicationStyle,
        measure: Measure,
        x: float,
        y: float,
        width: float,
        note_index: int,
        spanners: _OpenSpanners,
        *,
        draw_number: bool,
        number_x: float,
        number_baseline: float,
        start_repeat_joined: bool,
        joined_repeat_start: Measure | None,
        repeat_start_x: float | None = None,
        attributes: tuple[tuple[str, float], ...],
        pitch_overrides: _PitchOverrides | None = None,
        draw_tempo: bool,
        draw_terminal: bool,
        tuplet_lanes: dict[tuple[int, LaneKey | None], list[list[_Anchor]]],
        draw_end_bar: bool = True,
        shared_positions: dict[Fraction, float] | None = None,
        note_groups: dict[Fraction, int] | None = None,
        playback_start: Fraction = Fraction(0),
        playback_tick_offset: int = 0,
        part_index: int = 0,
        part_layout: _PartLayout | None = None,
        end_bar_sections: tuple[tuple[float, float], ...] = (),
        common_shortest: Fraction | None = None,
        instrument_profile: InstrumentProfile = "general",
    ) -> int:
        # The first visual piece of a long note keeps the tie flag, but
        # its displayed duration excludes the following extension strokes.
        tie_ends = {
            (lane_key(event), start): playback_start + start + event.duration
            for start, event in event_onsets(measure)
            if event.tie_start
        }
        visual_events = _visual_events(measure)
        lane_groups = _measure_render_lanes(visual_events)
        if part_layout is not None and part_layout.lanes:
            lane_groups = [
                [event for event in visual_events if lane_key(event) == key]
                for key in part_layout.lanes
            ]
        bar_top, bar_bottom = _measure_bar_offsets(measure, style)
        if part_layout is not None:
            bar_top, bar_bottom = part_layout.bar_top, part_layout.bar_bottom
        note_baseline = (
            y + style.event_baseline
            if part_layout is None or len(part_layout.lanes) < 2
            else None
        )
        start_bar_x = repeat_start_x if repeat_start_x is not None else x
        start_bar_x = _inset_barline(
            start_bar_x, style.page_width, _barline_stroke(style) * _BARLINE_THICK_RATIO
        )
        end_bar_x = _inset_barline(
            x + width, style.page_width, _barline_stroke(style) * _BARLINE_THICK_RATIO
        )
        active_bar_sections = (
            _voice_bar_sections(part_layout.lanes, visual_events, style)
            if part_layout is not None
            else ()
        )
        if measure.repeat_start and not start_repeat_joined:
            for top, bottom in active_bar_sections or ((bar_top, bar_bottom),):
                _draw_barline(
                    scene,
                    start_bar_x,
                    y + top,
                    y + bottom,
                    style,
                    kind="repeat-start",
                    note_baseline=note_baseline,
                )
        if draw_number:
            if measure.repeat_start:
                number_x = start_bar_x
            label = str(measure.display_number)
            ink_left, _, ink_right, _ = font_registry().ink_bounds(
                label, style.measure_number_size, style.score_label_weight
            )
            scene.add(
                _text(
                    "measure-no",
                    max(1.0 - ink_left, number_x - (ink_left + ink_right) / 2),
                    y + number_baseline,
                    label,
                    style.measure_number_size,
                    weight=style.score_label_weight,
                )
            )
        repeat_count = max(1, int(getattr(measure, "repeat_count", 1) or 1))
        if repeat_count > 1:
            scene.add(
                _text(
                    "repeat-count",
                    x + width - 7,
                    y - 9,
                    f"*{repeat_count}",
                    style.measure_number_size,
                    anchor="end",
                    weight=style.score_label_weight,
                )
            )
        if draw_tempo and measure.tempo is not None:
            label = f"♩={measure.tempo}"
            left = x + 7
            if draw_number:
                left += (
                    font_registry().measure(
                        str(measure.display_number),
                        style.measure_number_size,
                        style.score_label_weight,
                    )
                    + 6
                )
            right = x + width - 7
            if repeat_count > 1:
                right -= (
                    font_registry().measure(
                        f"*{repeat_count}",
                        style.measure_number_size,
                        style.score_label_weight,
                    )
                    + 6
                )
            scene.add(
                _text(
                    "tempo-mark",
                    (left + right) / 2,
                    y - 9,
                    label,
                    style.annotation_size,
                    anchor="middle",
                    weight=style.score_label_weight,
                )
            )
        for label, baseline in attributes:
            scene.add(
                _text(
                    "measure-attribute",
                    x + _MEASURE_ATTRIBUTE_INSET,
                    y + baseline,
                    label,
                    style.annotation_size,
                    weight=style.score_label_weight,
                )
            )
        # 跳房子括号由 _draw_ending_brackets 在系统级统一绘制（跨小节连线、
        # 跨系统续接），这里不再按小节单独画。
        anchors: list[_Anchor] = []
        # The shared profile reserves notation/attachment ink once. Derived
        # rhythm spans are clipped to these same measure boundaries.
        barline_stroke = _barline_stroke(style)
        clip_left = x + max(
            style.barline_gutter,
            start_bar_x
            - x
            + (_REPEAT_START_DOT_OFFSET + _REPEAT_DOT_RADIUS_RATIO) * barline_stroke
            + style.accidental_clearance
            if measure.repeat_start
            else 0.0,
        )
        clip_right = (
            x
            + width
            - max(
                style.barline_gutter,
                x
                + width
                - end_bar_x
                + (_REPEAT_END_DOT_OFFSET + _REPEAT_DOT_RADIUS_RATIO) * barline_stroke
                + style.accidental_clearance
                if measure.repeat_end
                else 0.0,
            )
        )
        if measure.multi_rest_count > 1:
            size = style.note_size
            axis = y + _multi_rest_axis(style)
            center = (clip_left + clip_right) / 2
            half = min(size * 1.5, (clip_right - clip_left) / 2)
            cap = size * 0.325
            strokes = [
                _line(
                    "multi-rest-bar",
                    center - half,
                    axis,
                    center + half,
                    axis,
                    size * 0.24,
                )
            ]
            strokes.extend(
                _line("multi-rest-cap", edge, axis - cap, edge, axis + cap, size * 0.12)
                for edge in (center - half, center + half)
            )
            for stroke in strokes:
                stroke.attrs["stroke"] = "#171717"
                scene.add(stroke)
            scene.add(
                _text(
                    "multi-rest-count",
                    center,
                    axis - cap - size * 0.07,
                    str(measure.multi_rest_count),
                    size,
                    anchor="middle",
                    font=style.note_font_face,
                    weight=style.note_font_weight,
                )
            )
        beat_boundaries = (
            _beat_boundaries(measure) if style.break_beams_at_beat else None
        )
        if lane_groups is None:
            events = sorted(
                enumerate(visual_events),
                key=lambda item: (
                    item[1].start if item[1].start is not None else Fraction(item[0]),
                    item[0],
                ),
            )
            ordered_events = [event for _source_index, event in events]
            event_positions = (
                [
                    shared_positions[event.start or Fraction(0)]
                    for event in ordered_events
                ]
                if shared_positions
                else _event_positions(
                    ordered_events,
                    clip_left,
                    clip_right,
                    measure,
                    style,
                    common_shortest=common_shortest,
                )
            )
            if shared_positions:
                event_positions = [
                    shared_positions.get(event.start or Fraction(0), position)
                    for event, position in zip(
                        ordered_events, event_positions, strict=True
                    )
                ]
            note_index = _draw_event_group(
                scene,
                style,
                events,
                event_positions,
                y + style.event_baseline,
                note_index,
                clip_right=clip_right,
                note_groups=note_groups,
                playback_start=playback_start,
                target_key=measure.target_key,
                tie_ends=tie_ends,
                playback_tick_offset=playback_tick_offset,
                part_index=part_index,
                spanners=spanners,
                lane=None,
                measure_left=x,
                measure_right=x + width,
                subtext_offset=0.0,
                anchors=anchors,
                pitch_overrides=pitch_overrides,
                instrument_profile=instrument_profile,
            )
        else:
            # 复调小节：每条声线独立成行，跨声线用 union onset 对齐，
            # 同一时刻各声线同 x。
            lane_probes: list[Measure | None] = [
                _lane_probe(measure, lane_events) for lane_events in lane_groups
            ]
            lane_positions = shared_positions or _shared_cell_positions(
                lane_probes,
                x,
                width,
                style,
                common_shortest=common_shortest,
            )
            lane_offsets = part_layout.lanes if part_layout is not None else {}
            active_text_offset = _active_lane_offset(visual_events, lane_offsets)
            for lane_rank, lane_events in enumerate(lane_groups):
                if not lane_events:
                    continue
                key = lane_key(lane_events[0])
                baseline_offset = lane_offsets.get(key, lane_rank * style.voice_row_gap)
                lane_anchors: list[_Anchor] = []
                events = sorted(
                    enumerate(lane_events),
                    key=lambda item: (
                        item[1].start
                        if item[1].start is not None
                        else Fraction(item[0]),
                        item[0],
                    ),
                )
                ordered_events = [event for _source_index, event in events]
                event_positions = (
                    [
                        lane_positions[event.start or Fraction(0)]
                        for event in ordered_events
                    ]
                    if lane_positions
                    else _event_positions(
                        ordered_events,
                        clip_left,
                        clip_right,
                        measure,
                        style,
                        common_shortest=common_shortest,
                    )
                )
                if lane_positions:
                    event_positions = [
                        lane_positions.get(event.start or Fraction(0), position)
                        for event, position in zip(
                            ordered_events, event_positions, strict=True
                        )
                    ]
                note_index = _draw_event_group(
                    scene,
                    style,
                    events,
                    event_positions,
                    y + style.event_baseline + baseline_offset,
                    note_index,
                    clip_right=clip_right,
                    note_groups=note_groups,
                    playback_start=playback_start,
                    target_key=measure.target_key,
                    tie_ends=tie_ends,
                    playback_tick_offset=playback_tick_offset,
                    part_index=part_index,
                    spanners=spanners,
                    lane=key,
                    measure_left=x,
                    measure_right=x + width,
                    # Clear the lower rows that are present in this measure.
                    subtext_offset=max(0.0, active_text_offset - baseline_offset),
                    anchors=lane_anchors,
                    pitch_overrides=pitch_overrides,
                    instrument_profile=instrument_profile,
                )
                _draw_rhythm_lines(
                    scene, lane_anchors, clip_left, clip_right, style, beat_boundaries
                )
                tuplet_lanes.setdefault((part_index, key), []).append(lane_anchors)
                anchors.extend(lane_anchors)
        if lane_groups is None:
            _draw_rhythm_lines(
                scene, anchors, clip_left, clip_right, style, beat_boundaries
            )
            if anchors:
                tuplet_lanes.setdefault((part_index, None), []).append(anchors)
        text_offset = part_layout.text_offset if part_layout is not None else 0.0
        # 事件最终 x 坐标跨度表（共享定位/复调/拥挤回退等路径后的真实位置），
        # 供歌词/注解按 start 查找覆盖事件精确锚定。stable sort 保证同 start
        # 时先画的声线（歌词所在的 voice 1）优先。
        drawn_spans = sorted(
            (
                anchor.event.start,
                anchor.event.start + anchor.event.duration,
                anchor.x,
            )
            for anchor in anchors
            if anchor.event.start is not None
        )
        _draw_measure_text(
            scene,
            measure,
            x,
            y + text_offset,
            width,
            style,
            event_spans=drawn_spans,
            shared_positions=shared_positions,
            pitch_overrides=pitch_overrides,
        )
        if draw_end_bar:
            if joined_repeat_start is not None and part_layout is not None:
                active_bar_sections = _voice_bar_sections(
                    part_layout.lanes,
                    [*visual_events, *_visual_events(joined_repeat_start)],
                    style,
                )
            sections = (
                active_bar_sections or end_bar_sections or ((bar_top, bar_bottom),)
            )
            for top, bottom in sections:
                _draw_barline(
                    scene,
                    end_bar_x if measure.repeat_end or draw_terminal else x + width,
                    y + top,
                    y + bottom,
                    style,
                    kind=(
                        "repeat-both"
                        if joined_repeat_start is not None
                        else "repeat-end"
                        if measure.repeat_end
                        else "terminal"
                        if draw_terminal
                        else "normal"
                    ),
                    note_baseline=note_baseline,
                )
        if measure.syntax_error:
            _draw_syntax_error_mark(
                scene,
                style,
                measure.syntax_error,
                x,
                y + bar_top,
                y + bar_bottom,
                width,
                over_content=bool(visual_events),
            )
        return note_index


def _draw_syntax_error_mark(
    scene: PublicationScene,
    style: PublicationStyle,
    message: str,
    x: float,
    top: float,
    bottom: float,
    width: float,
    *,
    over_content: bool = False,
) -> None:
    """Outline a recovered measure and label why its content is missing.

    A fully dropped measure is empty, so its label can sit in the middle of the
    box. A dangling marker (for example a slide with no target note) is
    attached to a measure whose notes still render; there the box gets no fill
    and the label moves just above the staff so the notes stay readable.
    """
    inset = 1.5
    label_size = min(style.annotation_size * 1.2, max(10.0, width / 4.0))
    if over_content:
        label_size = min(label_size, 11.5)
        label_x = x + width - 2.0
        label_y = top - 3.0
        label_anchor: Literal["middle", "end"] = "end"
    else:
        label_x = x + width / 2
        label_y = (top + bottom) / 2 + label_size * 0.35
        label_anchor = "middle"
    label_width = _text_width("语法错误", label_size)
    label_pad_x = 4.0
    label_bg_x = (
        label_x - label_width - label_pad_x
        if label_anchor == "end"
        else label_x - label_width / 2 - label_pad_x
    )
    group = SceneNode(
        "g",
        {
            "class": "syntax-error-mark",
            "role": "img",
            "aria-label": f"语法错误：{message}",
            "data-syntax-error": "1",
            "data-syntax-error-over-content": "1" if over_content else "0",
        },
        children=[
            SceneNode(
                "rect",
                {
                    "class": "syntax-error-box",
                    "x": x + inset,
                    "y": top + inset,
                    "width": max(1.0, width - inset * 2),
                    "height": max(1.0, bottom - top - inset * 2),
                    "rx": 3,
                    "fill": "none" if over_content else "#fecaca",
                    "fill-opacity": 0.0 if over_content else 0.35,
                    "stroke": "#dc2626",
                    "stroke-width": 1.2,
                    "stroke-dasharray": "5 3",
                },
            ),
            SceneNode(
                "rect",
                {
                    "class": "syntax-error-label-bg",
                    "x": label_bg_x,
                    "y": label_y - label_size * 1.05,
                    "width": label_width + label_pad_x * 2,
                    "height": label_size * 1.35,
                    "rx": 3,
                    "fill": "#ffffff",
                    "fill-opacity": 0.88,
                },
            ),
            _text(
                "syntax-error-label",
                label_x,
                label_y,
                "语法错误",
                label_size,
                anchor=label_anchor,
                attrs={"fill": "#b91c1c"},
            ),
        ],
    )
    scene.add(group)


def _measure_render_lanes(visual_events: list[Event]) -> list[list[Event]] | None:
    """真复调小节按声线分组视觉事件（含 extension 槽位），否则返回 None。

    仅在同一 staff 上不同 voice 时间重叠时拆分；分组顺序与
    ``group_event_lanes`` 一致（voice 数字升序、staff 次之）。
    """
    # Extension slots still occupy musical time. Include them in overlap
    # detection; otherwise a later entry loses the sustained voice beside it.
    occupancy = [
        replace(event, kind="rest") if event.kind == "extension" else event
        for event in visual_events
    ]
    if not events_are_polyphonic(occupancy):
        return None
    lanes = group_event_lanes(occupancy)
    if len(lanes) < 2:
        return None
    grouped: dict[LaneKey, list[Event]] = {key: [] for key, _events in lanes}
    for event in visual_events:
        if event.kind == "rest" and event.hidden and event.tuplet_id is None:
            continue
        key = lane_key(event)
        if key in grouped:
            grouped[key].append(event)
    return [grouped[key] for key, _events in lanes]


def _lane_probe(measure: Measure, events: list[Event]) -> Measure:
    return Measure(
        source_number=measure.source_number,
        duration=measure.duration,
        events=events,
        beats_per_measure=measure.beats_per_measure,
        beat_type=measure.beat_type,
    )


def _draw_event_group(
    scene: PublicationScene,
    style: PublicationStyle,
    events: list[tuple[int, Event]],
    event_positions: list[float],
    baseline_y: float,
    note_index: int,
    *,
    clip_right: float,
    note_groups: dict[Fraction, int] | None,
    playback_start: Fraction,
    target_key: str,
    tie_ends: dict[tuple[LaneKey, Fraction], Fraction],
    playback_tick_offset: int,
    part_index: int,
    spanners: _OpenSpanners,
    lane: LaneKey | None,
    measure_left: float,
    measure_right: float,
    subtext_offset: float,
    anchors: list[_Anchor],
    pitch_overrides: _PitchOverrides | None = None,
    instrument_profile: InstrumentProfile = "general",
) -> int:
    """按给定水平位置绘制一组事件（单线小节的全组，或复调小节的一条声线）。"""
    for event_pos, (_source_index, event) in enumerate(events):
        event_x = event_positions[event_pos]
        note_group = (
            note_groups.get(event.start or Fraction(0)) if note_groups else None
        )
        anchor, consumed = _draw_event(
            scene,
            style,
            event,
            event_x,
            baseline_y,
            note_index,
            right_limit=clip_right,
            note_group=note_group,
            playback_tick=playback_tick_offset
            + to_tick(
                playback_start + (event.start or Fraction(0)), MIDI_TICKS_PER_BEAT
            ),
            part_index=part_index,
            subtext_offset=subtext_offset,
            instrument_profile=instrument_profile,
            pitch_rows=_event_pitch_override(pitch_overrides, event),
            content_bounds=(
                (measure_left, measure_right)
                if style.measures_per_system
                else (
                    measure_left + style.barline_gutter,
                    measure_right - style.barline_gutter,
                )
            ),
        )
        anchor.onset = playback_start + (event.start or Fraction(0))
        anchor.key = target_key
        anchor.tie_end = tie_ends.get((lane_key(event), event.start or Fraction(0)))
        anchors.append(anchor)
        if consumed:
            note_index += 1
        _route_spanners(
            scene,
            spanners,
            anchor,
            measure_left,
            measure_right,
            style,
            lane=lane if lane is not None else lane_key(event),
        )
    return note_index


def _measure_bar_offsets(
    measure: Measure, style: PublicationStyle, *, compact: bool = False
) -> tuple[float, float]:
    top = 14.0
    # Multiple staves are separated using their complete visible envelopes.
    # A legacy blank tail below every staff otherwise counts as extra space
    # again when packing parts and deciding how many systems fit on a page.
    bottom = style.event_baseline + style.note_size * 0.4 if compact else 66.0
    for event in measure.events:
        rows = pitch_layouts(event, style)
        notation_top = min((row.note_box.top for row in rows), default=-25.0)
        notation_bottom = max((row.note_box.bottom for row in rows), default=9.0)
        for row in rows:
            if row.accidental_box is not None:
                notation_top = min(notation_top, row.accidental_box.top)
            for box in row.octave_boxes:
                notation_top = min(notation_top, box.top)
                notation_bottom = max(notation_bottom, box.bottom)
        top = min(top, style.event_baseline + notation_top - 3.0)
        bottom = max(bottom, style.event_baseline + notation_bottom + 4.0)
        rhythm_lines = _rhythm_line_count(event)
        if rhythm_lines:
            base = style.event_baseline + _rhythm_line_offset(event, style)
            bottom = max(
                bottom,
                base + (rhythm_lines - 1) * style.rhythm_line_level_step + 2.0,
            )
    return top, bottom


def _inset_barline(x: float, page_width: float, stroke: float) -> float:
    return max(stroke / 2, min(page_width - stroke / 2, x))


def _bracket_groups(
    parts: list[_PartLayout], groups: list[tuple[int, int]]
) -> list[tuple[int, int]]:
    return [
        (start, end)
        for start, end in groups
        if end - start > 1 or len(parts[start].lanes) > 1
    ]


def _staff_bracket_width(style: PublicationStyle) -> float:
    return max(3.6, style.note_size * 0.16) * NOTATION_DOT_SCALE


def _staff_brace_offset(style: PublicationStyle) -> float:
    return style.stroke_width / 2 + style.note_size * (
        _STAFF_BRACE_WIDTH + _STAFF_BRACE_GAP
    )


def _opening_geometry(
    style: PublicationStyle,
    connected: bool,
    grouped: bool,
    repeat: bool,
    *,
    has_brace: bool = False,
) -> tuple[float, float, float]:
    left = style.margin_left
    half_stroke = style.stroke_width / 2
    repeat_shift = (
        _barline_stroke(style) * _BARLINE_THICK_RATIO / 2 + half_stroke
        if repeat
        else 0.0
    )
    stem_gap = _staff_bracket_width(style) * 1.8 if grouped else 0.0
    minimum_connector = half_stroke + stem_gap
    if has_brace:
        minimum_connector = max(minimum_connector, _staff_brace_offset(style) + 0.5)
    connector = max(minimum_connector, left - 2.0 - repeat_shift)
    repeat_x = max(left, _barline_stroke(style) * _BARLINE_THICK_RATIO / 2)
    if repeat and connected:
        repeat_x = max(
            repeat_x,
            connector
            + half_stroke
            + 2.0
            + _barline_stroke(style) * _BARLINE_THICK_RATIO / 2,
        )
    return connector, connector - stem_gap, repeat_x


def _draw_staff_bracket(
    scene: PublicationScene,
    left: float,
    top: float,
    bottom: float,
    width: float,
    *,
    tip: float,
) -> None:
    right = left + width
    rise = width * _STAFF_BRACKET_HOOK_RISE
    shoulder = width * 0.25
    reach = tip - right
    path = (
        f"M {left:g} {top:g} "
        f"C {right:g} {top:g} {right + 0.58 * reach:g} {top - 0.23 * rise:g} "
        f"{tip:g} {top - rise:g} "
        f"C {tip - 0.18 * reach:g} {top - 0.35 * rise:g} "
        f"{right + 0.24 * reach:g} {top + 0.12 * shoulder:g} "
        f"{right:g} {top + shoulder:g} "
        f"V {bottom - shoulder:g} "
        f"C {right + 0.24 * reach:g} {bottom - 0.12 * shoulder:g} "
        f"{tip - 0.18 * reach:g} {bottom + 0.35 * rise:g} "
        f"{tip:g} {bottom + rise:g} "
        f"C {right + 0.58 * reach:g} {bottom + 0.23 * rise:g} "
        f"{right:g} {bottom:g} {left:g} {bottom:g} Z"
    )
    scene.add(
        SceneNode(
            "path",
            {"class": "system-bracket group-brace", "d": path, "fill": "#171717"},
            geometry_bbox=BBox(
                left,
                top - rise,
                tip - left,
                bottom - top + 2 * rise,
            ),
            ink_boxes=(
                BBox(left, top, width, bottom - top),
                BBox(left, top - rise, tip - left, rise + shoulder),
                BBox(left, bottom - shoulder, tip - left, rise + shoulder),
            ),
        )
    )


def _draw_staff_brace(
    scene: PublicationScene, left: float, top: float, bottom: float, width: float
) -> None:
    """Draw a pointed flower brace facing the common vertical system line."""
    if width <= 0 or bottom <= top:
        return
    h = bottom - top

    def point(x: float, y: float) -> str:
        return f"{left + x * width:g} {top + y * h:g}"

    path = (
        f"M {point(1, 0)} "
        f"C {point(0.37, 0.035)} {point(0, 0.09)} {point(0, 0.15)} "
        f"C {point(0, 0.23)} {point(0.59, 0.33)} {point(0.59, 0.41)} "
        f"C {point(0.59, 0.45)} {point(0.28, 0.48)} {point(0, 0.50)} "
        f"C {point(0.28, 0.52)} {point(0.59, 0.55)} {point(0.59, 0.59)} "
        f"C {point(0.59, 0.67)} {point(0, 0.77)} {point(0, 0.85)} "
        f"C {point(0, 0.91)} {point(0.37, 0.965)} {point(1, 1)} "
        f"C {point(0.65, 0.965)} {point(0.36, 0.913)} {point(0.36, 0.875)} "
        f"C {point(0.36, 0.813)} {point(1, 0.72)} {point(1, 0.63)} "
        f"C {point(1, 0.57)} {point(0.49, 0.52)} {point(0.16, 0.50)} "
        f"C {point(0.49, 0.48)} {point(1, 0.43)} {point(1, 0.37)} "
        f"C {point(1, 0.28)} {point(0.36, 0.187)} {point(0.36, 0.125)} "
        f"C {point(0.36, 0.087)} {point(0.65, 0.035)} {point(1, 0)} Z"
    )
    scene.add(
        SceneNode(
            "path",
            {"class": "system-brace", "d": path, "fill": "#171717"},
            geometry_bbox=BBox(left, top, width, h),
        )
    )


def _active_lane_offset(
    events: list[Event], lane_offsets: dict[LaneKey, float]
) -> float:
    return max(
        (lane_offsets.get(lane_key(event), 0.0) for event in events), default=0.0
    )


def _voice_bar_sections(
    lanes: dict[LaneKey, float],
    visible: list[Event],
    style: PublicationStyle,
) -> tuple[tuple[float, float], ...]:
    if len(lanes) < 2:
        return ()
    offsets = list(lanes.values())
    gap = min(right - left for left, right in zip(offsets, offsets[1:]))
    half_height = min(style.note_size * 0.625, gap * 0.37)
    axis = style.event_baseline - style.note_size * 0.30
    active_lanes = {lane_key(event) for event in visible}
    return tuple(
        (axis + offset - half_height, axis + offset + half_height)
        for key, offset in lanes.items()
        if key in active_lanes
    )


def _barline_stroke(style: PublicationStyle) -> float:
    return max(1.0, 1.25 * style.note_size * 0.065)


def _ordinary_bar_span(
    top: float, bottom: float, note_baseline: float, style: PublicationStyle
) -> tuple[float, float]:
    height = min(1.25 * style.note_size, bottom - top)
    center = note_baseline - style.note_size * 0.30
    top = max(top, min(bottom - height, center - height / 2))
    return top, top + height


def _draw_barline(
    scene: PublicationScene,
    x: float,
    top: float,
    bottom: float,
    style: PublicationStyle,
    *,
    kind: Literal["normal", "terminal", "repeat-start", "repeat-end", "repeat-both"],
    note_baseline: float | None = None,
) -> None:
    thin = _barline_stroke(style)
    if note_baseline is not None:
        top, bottom = _ordinary_bar_span(top, bottom, note_baseline, style)

    if kind == "normal":
        x = _inset_barline(x, style.page_width, thin)
        lines = ((x, thin),)
        cls = "measure"
    else:
        thick = _BARLINE_THICK_RATIO * thin
        x = _inset_barline(x, style.page_width, thick)
        gap = _BARLINE_GAP_RATIO * thin + (thin + thick) / 2
        direction = 1 if kind == "repeat-start" else -1
        lines = ((x, thick), (x + direction * gap, thin))
        cls = (
            "measure terminal-barline"
            if kind == "terminal"
            else "measure repeat-barline"
        )
        dot_offsets = {
            "repeat-start": (_REPEAT_START_DOT_OFFSET,),
            "repeat-end": (-_REPEAT_END_DOT_OFFSET,),
            "repeat-both": (-_REPEAT_END_DOT_OFFSET, 3.9),
        }
        for offset in dot_offsets.get(kind, ()):
            dot_x = x + offset * thin
            for position in (0.38, 0.62):
                scene.add(
                    _circle(
                        "repeat-dot",
                        dot_x,
                        top + (bottom - top) * position,
                        _REPEAT_DOT_RADIUS_RATIO * thin,
                        fill=True,
                    )
                )

    for line_x, stroke in lines:
        node = _line(cls, line_x, top, line_x, bottom, stroke)
        node.attrs["stroke-linecap"] = "butt"
        scene.add(node)


def _normalize_parts(scores: list[JianpuScore]) -> list[list[JianpuScore]]:
    return score_parts(scores)


def _assign_display_measure_numbers(
    parts: list[list[JianpuScore]], initial_measure_number: int
) -> None:
    current = max(1, int(initial_measure_number))
    if len(parts) <= 1:
        for score in parts[0] if parts else []:
            current = _assign_score_measure_numbers(score, current)
        return
    for page_index in range(max(len(part_pages) for part_pages in parts)):
        page_span = 0
        for part_pages in parts:
            if page_index >= len(part_pages):
                continue
            page_span = max(
                page_span,
                sum(
                    max(1, int(getattr(measure, "repeat_count", 1) or 1))
                    for measure in part_pages[page_index].measures
                ),
            )
            _assign_score_measure_numbers(part_pages[page_index], current)
        current += page_span


def _assign_score_measure_numbers(score: JianpuScore, start: int) -> int:
    current = start
    for measure in score.measures:
        measure.display_number = current
        for block in measure.text_blocks:
            if block.role == "measure_number":
                block.text = str(current)
                block.measure_number = current
        current += max(1, int(getattr(measure, "repeat_count", 1) or 1))
    return current


def _flatten_measures(score_pages: list[JianpuScore]) -> list[Measure]:
    return [measure for score in score_pages for measure in score.measures]


def _register_measure_box(
    scene: PublicationScene,
    *,
    index: int,
    part_index: int,
    x: float,
    width: float,
    bar_top: float,
    bar_bottom: float,
    nodes: list[SceneNode],
    measure: Measure,
) -> None:
    """Record the clickable area of the measure just drawn.

    The system layout knows the horizontal span and staff extent; the ink union
    adds lyrics, annotations and octave dots that extend past the staff.
    """
    ink = _nodes_ink_bbox(nodes)
    top = min(ink.y, bar_top) if ink is not None else bar_top
    bottom = max(ink.y + ink.height, bar_bottom) if ink is not None else bar_bottom
    # Ending brackets, tuplets and measure numbers sit above the staff.
    top -= 26.0
    bottom += 6.0
    scene.measure_boxes.append(
        MeasureBox(
            index=index,
            part_index=part_index,
            x=x,
            y=top,
            width=width,
            height=bottom - top,
            source_page_index=measure.source_page_index,
            source_start=measure.source_start_utf16,
            source_end=measure.source_end_utf16,
            key=measure.source_key,
            beats=measure.beats_per_measure,
            beat_type=measure.beat_type,
        )
    )


def _nodes_ink_bbox(nodes: list[SceneNode]) -> BBox | None:
    boxes = [box for node in nodes if (box := _scene_node_bbox(node)) is not None]
    if not boxes:
        return None
    left = min(box.x for box in boxes)
    top = min(box.y for box in boxes)
    right = max(box.x + box.width for box in boxes)
    bottom = max(box.y + box.height for box in boxes)
    return BBox(left, top, right - left, bottom - top)


def _scene_node_bbox(node: SceneNode) -> BBox | None:
    boxes = list(node.ink_boxes)
    if node.geometry_bbox is not None:
        boxes.append(node.geometry_bbox)
    raw = node.attrs.get("data-bbox")
    if raw is not None:
        try:
            values = [float(value) for value in str(raw).split()]
        except ValueError:
            values = []
        if len(values) == 4:
            boxes.append(BBox(*values))
    if node.tag == "line":
        try:
            x1 = float(node.attrs["x1"])
            y1 = float(node.attrs["y1"])
            x2 = float(node.attrs["x2"])
            y2 = float(node.attrs["y2"])
        except (KeyError, ValueError):
            pass
        else:
            boxes.append(BBox(min(x1, x2), min(y1, y2), abs(x2 - x1), abs(y2 - y1)))
    elif node.tag == "circle":
        try:
            cx = float(node.attrs["cx"])
            cy = float(node.attrs["cy"])
            radius = float(node.attrs["r"])
        except (KeyError, ValueError):
            pass
        else:
            boxes.append(BBox(cx - radius, cy - radius, radius * 2, radius * 2))
    elif node.tag == "rect":
        try:
            rx = float(node.attrs["x"])
            ry = float(node.attrs["y"])
            rw = float(node.attrs["width"])
            rh = float(node.attrs["height"])
        except (KeyError, ValueError):
            pass
        else:
            boxes.append(BBox(rx, ry, rw, rh))
    for child in node.children:
        child_box = _scene_node_bbox(child)
        if child_box is not None:
            boxes.append(child_box)
    if not boxes:
        return None
    left = min(box.x for box in boxes)
    top = min(box.y for box in boxes)
    right = max(box.x + box.width for box in boxes)
    bottom = max(box.y + box.height for box in boxes)
    return BBox(left, top, right - left, bottom - top)


def _measure_attribute_labels(measure: Measure) -> tuple[str, str]:
    return f"1={measure.target_key}", f"{measure.beats_per_measure}/{measure.beat_type}"


def _measure_number_baseline(style: PublicationStyle) -> float:
    bar_top = style.event_baseline - style.note_size * (0.30 + 1.25 / 2)
    return bar_top - 2 * style.event_clearance


def _measure_attribute_box(label: str, style: PublicationStyle) -> InkBox:
    left, top, right, bottom = font_registry().ink_bounds(
        label, style.annotation_size, style.score_label_weight
    )
    return InkBox(
        _MEASURE_ATTRIBUTE_INSET + left, top, _MEASURE_ATTRIBUTE_INSET + right, bottom
    )


def _changed_measure_attributes(
    current: list[Measure | None], preceding: list[Measure | None]
) -> dict[int, tuple[str, ...]]:
    labels = {
        index: _measure_attribute_labels(measure)
        for index, measure in enumerate(current)
        if measure is not None
    }
    previous_labels = {
        index: _measure_attribute_labels(measure)
        for index, measure in enumerate(preceding)
        if measure is not None
    }
    attributes: dict[int, list[str]] = {}
    for attribute_index in (0, 1):
        changed = [
            index
            for index, pair in labels.items()
            if index in previous_labels
            and pair[attribute_index] != previous_labels[index][attribute_index]
        ]
        if not changed:
            continue
        # A score-wide change needs one label. Distinct staff settings still
        # need their own labels at the parts that actually change.
        if len({pair[attribute_index] for pair in labels.values()}) == 1:
            changed = [next(iter(labels))]
        for index in changed:
            attributes.setdefault(index, []).append(labels[index][attribute_index])
    return {index: tuple(values) for index, values in attributes.items()}


def _system_measure_attribute_rows(
    system: _System, part_index: int, style: PublicationStyle, content_top: float
) -> tuple[dict[int, tuple[tuple[str, float], ...]], float]:
    lines_by_measure = {}
    for cell, width in zip(system.cells, system.widths, strict=True):
        labels = cell.attributes.get(part_index)
        if not labels:
            continue
        combined = "  ".join(labels)
        lines_by_measure[cell.index] = (
            (combined,)
            if _measure_attribute_box(combined, style).right <= width - 4.0
            else labels
        )
    if not lines_by_measure:
        return {}, content_top
    boxes = [
        _measure_attribute_box(label, style)
        for lines in lines_by_measure.values()
        for label in lines
    ]
    ink_top = min(box.top for box in boxes)
    ink_bottom = max(box.bottom for box in boxes)
    step = ink_bottom - ink_top + style.event_clearance
    max_lines = max(map(len, lines_by_measure.values()))
    # Keep the first line at a shared baseline above the already measured
    # numbers, tempo, notes, and ornaments throughout this system.
    baseline = content_top - style.event_clearance - ink_bottom - (max_lines - 1) * step
    return {
        index: tuple(
            (label, baseline + line * step) for line, label in enumerate(lines)
        )
        for index, lines in lines_by_measure.items()
    }, baseline + ink_top


def _tempo_header_min_width(measure: Measure, style: PublicationStyle) -> float:
    labels = [
        (str(measure.display_number), style.measure_number_size),
        (f"♩={measure.tempo}", style.annotation_size),
    ]
    if measure.repeat_count > 1:
        labels.append((f"*{measure.repeat_count}", style.measure_number_size))
    widths = [
        font_registry().measure(label, size, style.score_label_weight)
        for label, size in labels
    ]
    return 14.0 + sum(widths) + 6.0 * (len(widths) - 1)


def _cached_spacing_profile(
    spacing_cache: RenderPlanCache | None,
    measures: list[Measure | None],
    style: PublicationStyle,
    style_key: str,
    common_shortest: Fraction | None,
) -> MeasureSpacing:
    """Memoise ``_spacing_profile``, which dominates cell construction.

    Returns an immutable ``MeasureSpacing``, so a cached result can be shared.
    """
    if spacing_cache is None:
        return _spacing_profile(measures, style, common_shortest=common_shortest)
    signature = spacing_signature(
        measures=measures, style_key=style_key, common_shortest=common_shortest
    )
    cached = spacing_cache.get_spacing(signature)
    if cached is not None:
        return cached
    profile = _spacing_profile(measures, style, common_shortest=common_shortest)
    spacing_cache.put_spacing(signature, profile)
    return profile


def _build_cells(
    parts: list[list[JianpuScore]],
    style: PublicationStyle,
    spacing_cache: RenderPlanCache | None = None,
    *,
    has_brace: bool = False,
) -> list[_Cell]:
    source_measures = [_flatten_measures(part) for part in parts]
    source_count = max((len(items) for items in source_measures), default=0)
    cells: list[_Cell] = []
    source_index = 0
    while source_index < source_count:
        measures = [
            items[source_index] if source_index < len(items) else None
            for items in source_measures
        ]
        count = measures[0].multi_rest_count if measures[0] is not None else 1
        if count > 1 and all(
            m is not None
            and m.multi_rest_count == count
            and len(track) >= source_index + count
            and not any(
                child.new_system
                or child.new_page
                or child.source_page_index != m.source_page_index
                for child in track[source_index + 1 : source_index + count]
            )
            for m, track in zip(measures, source_measures, strict=True)
        ):
            measures = [
                replace(
                    m,
                    duration=sum(
                        child.duration
                        for child in track[source_index : source_index + count]
                    ),
                    events=[],
                    beats=[],
                )
                for m, track in zip(measures, source_measures, strict=True)
                if m is not None
            ]
        else:
            count = 1
            measures = [
                replace(m, multi_rest_count=1)
                if m is not None and m.multi_rest_count > 1
                else m
                for m in measures
            ]
        index = len(cells)
        present = [measure for measure in measures if measure is not None]
        cells.append(
            _Cell(
                index,
                measures,
                style.minimum_measure_width,
                forced_system=any(measure.new_system for measure in present),
                forced_page=any(measure.new_page for measure in present),
                collapsed_before=source_index - index,
            )
        )
        source_index += count
    shortest = _system_common_shortest_duration(cells)
    grouped = any(end - start > 1 for start, end in _part_groups(parts))
    if len(parts) == 1 and any(measure.repeat_start for measure in source_measures[0]):
        grouped = any(
            _measure_render_lanes(_visual_events(measure)) is not None
            for measure in source_measures[0]
        )
    repeat_x = _opening_geometry(
        style, len(parts) > 1 or grouped, grouped, True, has_brace=has_brace
    )[2]
    # The style is identical for every cell, so hash it once per layout.
    style_key = repr(style) if spacing_cache is not None else ""
    barline_stroke = _barline_stroke(style)
    for cell in cells:
        profile = _cached_spacing_profile(
            spacing_cache, cell.measures, style, style_key, shortest
        )
        cell.spacing = profile
        if repeat_x > style.margin_left + 1e-6 and any(
            m is not None and m.repeat_start for m in cell.measures
        ):
            cell.edge_left = max(
                0.0,
                repeat_x
                - style.margin_left
                + (_REPEAT_START_DOT_OFFSET + _REPEAT_DOT_RADIUS_RATIO) * barline_stroke
                + style.accidental_clearance
                - style.barline_gutter,
            )
        end_shift = (
            _barline_stroke(style) * _BARLINE_THICK_RATIO / 2 - style.margin_right
        )
        if end_shift > 0:
            if any(m is not None and m.repeat_end for m in cell.measures):
                cell.edge_right = max(
                    0.0,
                    end_shift
                    + (_REPEAT_END_DOT_OFFSET + _REPEAT_DOT_RADIUS_RATIO)
                    * barline_stroke
                    + style.accidental_clearance
                    - style.barline_gutter,
                )
            elif any(
                cell.source_index + (m.multi_rest_count if m is not None else 1)
                == len(track)
                for m, track in zip(cell.measures, source_measures, strict=True)
            ):
                cell.edge_right = max(
                    0.0,
                    end_shift + 4.1 * barline_stroke - style.barline_gutter,
                )
        gutters = 2 * style.barline_gutter + cell.edge_left + cell.edge_right
        cell.minimum_width = profile.minimum_width + gutters
        if any(m is not None and m.multi_rest_count > 1 for m in cell.measures):
            cell.minimum_width = max(
                cell.minimum_width, style.note_size * 3.2 + gutters
            )
        if cell.index:
            cell.attributes = _changed_measure_attributes(
                cell.measures, cells[cell.index - 1].measures
            )
            cell.minimum_width = max(
                cell.minimum_width,
                max(
                    (
                        _measure_attribute_box(label, style).right + 4.0
                        for labels in cell.attributes.values()
                        for label in labels
                    ),
                    default=0.0,
                ),
            )
        cell.width = max(
            style.minimum_measure_width,
            cell.minimum_width,
            profile.natural_width + gutters,
        )
        current = cell.measures[0]
        previous = cells[cell.index - 1].measures[0] if cell.index else None
        if current is not None and previous is not None:
            cell.tempo_change = current.tempo != previous.tempo
            if cell.tempo_change:
                header_width = _tempo_header_min_width(current, style)
                cell.minimum_width = max(cell.minimum_width, header_width)
                cell.width = max(cell.width, header_width)
    return cells


def _document_chord_layer_style(
    parts: list[list[JianpuScore]], style: PublicationStyle
) -> PublicationStyle:
    """Align equal-size chord stacks to the largest attachment-safe layer gap."""
    max_layers = max(
        (
            len(event.pitches)
            for part in parts
            for score in part
            for measure in score.measures
            for event in measure.events
        ),
        default=1,
    )
    if max_layers < 2:
        return style
    gaps = [style.chord_layer_gap] * (max_layers - 1)
    resolved = style
    for _ in range(4):
        resolved = replace(resolved, chord_layer_gaps=tuple(gaps))
        required = list(gaps)
        for part in parts:
            for score in part:
                for measure in score.measures:
                    for event in measure.events:
                        if len(event.pitches) < 2:
                            continue
                        rows = pitch_layouts(event, resolved)
                        chord_size_index = len(rows) - 2
                        required[chord_size_index] = max(
                            required[chord_size_index],
                            *(
                                lower.y - upper.y
                                for upper, lower in zip(rows, rows[1:], strict=False)
                            ),
                        )
        if required == gaps:
            break
        gaps = required
    return replace(resolved, chord_layer_gaps=tuple(gaps))


def _spacing_lanes(
    measures: list[Measure | None],
) -> list[tuple[Measure, list[Event]]]:
    result: list[tuple[Measure, list[Event]]] = []
    for measure in measures:
        if measure is None:
            continue
        visual = _visual_events(measure)
        groups = _measure_render_lanes(visual) or [visual]
        for events in groups:
            ordered = sorted(events, key=lambda event: event.start or Fraction(0))
            # A simultaneous event adds ink constraints, not a new time slot.
            # Separate coincident events into independent spacing sequences so
            # no onset dictionary can overwrite another event's requirement.
            sequences: list[list[Event]] = []
            for event in ordered:
                sequence = next(
                    (items for items in sequences if items[-1].start != event.start),
                    None,
                )
                if sequence is None:
                    sequence = []
                    sequences.append(sequence)
                sequence.append(event)
            result.extend((measure, items) for items in sequences)
    return result


def _spacing_profile(
    measures: list[Measure | None],
    style: PublicationStyle,
    *,
    common_shortest: Fraction | None = None,
) -> MeasureSpacing:
    lanes: list[SpacingLane] = []
    for measure, events in _spacing_lanes(measures):
        items = []
        for event in events:
            layout = measure_event_layout(replace(event, lyric=None, lyrics={}), style)
            parts = list(layout.parts)
            if _rhythm_line_count(event):
                extent = (
                    style.rhythm_line_break_segment_extent
                    if style.break_beams_at_beat
                    else style.rhythm_line_side_extent
                )
                parts.append(VisualPart("rhythm-edge", InkBox(-extent, 0, extent, 0)))
            items.append(SpacingItem(event, tuple(parts)))
        lanes.append(SpacingLane(tuple(items), tuple(_beat_boundaries(measure))))
    for measure in measures:
        if measure is None:
            continue
        verses: dict[int, list[SpacingItem]] = {}
        for block in _measure_text_blocks(measure):
            if block.role != "lyric" or block.start is None:
                continue
            box = lyric_text_box(block.text, block.font_size or style.lyric_size)
            event = Event("rest", Fraction(0), start=block.start)
            verses.setdefault(block.lyric_verse or 1, []).append(
                SpacingItem(event, (VisualPart("lyric", box),))
            )
        lanes.extend(
            SpacingLane(tuple(items), rhythmic=False) for items in verses.values()
        )
    duration = max(
        (measure.duration for measure in measures if measure is not None),
        default=Fraction(1),
    )
    return measure_spacing(
        tuple(lanes), duration, style, common_shortest=common_shortest
    )


def _playback_group_map(cells: list[_Cell]) -> dict[int, dict[Fraction, int]]:
    """Stable original-score onset IDs shared with MIDI source-position markers.

    Repeated performances refer back to these IDs; they do not add SVG groups.
    """
    measures = [cell.measures for cell in cells]
    boundaries = measure_boundaries(measures)
    groups = score_onset_groups(measures)
    return {
        cell.index: {
            start: groups[boundaries[index] + start]
            for measure in cell.measures
            if measure is not None
            for start, event in event_onsets(measure)
            if event.kind == "note" and event.pitches
        }
        for index, cell in enumerate(cells)
    }


def _shared_cell_positions(
    measures: list[Measure | None],
    x: float,
    width: float,
    style: PublicationStyle,
    *,
    common_shortest: Fraction | None = None,
) -> dict[Fraction, float]:
    profile = _spacing_profile(measures, style, common_shortest=common_shortest)
    return profile.positions(x + style.barline_gutter, x + width - style.barline_gutter)


def _system_common_shortest_duration(cells: list[_Cell]) -> Fraction:
    """Return the prevailing shortest duration across the measures in a system."""
    shortest_per_cell: list[Fraction] = []
    for cell in cells:
        durations = [
            event.duration
            for measure in cell.measures
            if measure is not None
            for event in _visual_events(measure)
            if event.duration > 0
        ]
        if durations:
            shortest_per_cell.append(min(durations))
    if not shortest_per_cell:
        return Fraction(1, 2)
    counts = Counter(shortest_per_cell)
    prevailing = min(counts, key=lambda value: (-counts[value], value))
    return min(prevailing, Fraction(1, 2))


def _beat_boundaries(measure: Measure) -> list[Fraction]:
    return beat_group_boundaries(measure)


def _continuing_spanners_by_cell(
    cells: list[_Cell],
) -> list[set[tuple[int, str]]]:
    """Return active part-level spanners immediately before each cell."""

    states: list[set[tuple[int, str]]] = []
    active: Counter[tuple[int, str]] = Counter()
    for cell in cells:
        states.append({key for key, count in active.items() if count > 0})
        for part_index, measure in enumerate(cell.measures):
            if measure is None:
                continue
            for event in measure.events:
                for kind in ("tie", "slur", "slide", "trill"):
                    key = (part_index, kind)
                    if getattr(event, f"{kind}_stop") and active[key] > 0:
                        active[key] -= 1
                    if getattr(event, f"{kind}_start"):
                        active[key] += 1
    return states


def _cached_system_part_layouts(
    layout_cache: RenderPlanCache | None,
    row: list[_Cell],
    widths: Any,
    style: PublicationStyle,
    part_keys: Any,
    **kwargs: Any,
) -> list[_PartLayout]:
    """Memoise ``_system_part_layouts``, which dominates row planning.

    Pure function of its arguments, so a signature hit is identical to a fresh
    call. Layouts are treated as immutable by the caller.
    """
    if layout_cache is None:
        return _system_part_layouts(row, widths, style, part_keys, **kwargs)
    signature = layout_signature(
        measures=[m for cell in row for m in cell.measures],
        widths=tuple(widths),
        part_keys=part_keys,
        kwargs=kwargs,
    )
    cached = layout_cache.get_layout(signature)
    if cached is not None:
        return cached
    layouts = _system_part_layouts(row, widths, style, part_keys, **kwargs)
    layout_cache.put_layout(signature, layouts)
    return layouts


def _break_systems(
    cells: list[_Cell],
    style: PublicationStyle,
    part_count: int,
    *,
    part_groups: list[tuple[int, int]] | None = None,
    brace_starts: tuple[int, ...] = (),
    part_names: dict[int, str] | None = None,
    ending_spans_by_part: list[list[EndingSpan]] | None = None,
    show_measure_numbers: bool = True,
    layout_cache: RenderPlanCache | None = None,
) -> list[_System]:
    if not cells:
        return []
    systems: list[_System] = []
    part_keys: list[list[LaneKey]] = []
    for index in range(part_count):
        events = [
            event
            for cell in cells
            if index < len(cell.measures) and cell.measures[index] is not None
            for event in _visual_events(cell.measures[index])
        ]
        polyphonic = any(
            index < len(cell.measures)
            and cell.measures[index] is not None
            and _measure_render_lanes(_visual_events(cell.measures[index])) is not None
            for cell in cells
        )
        part_keys.append(
            [key for key, _ in group_event_lanes(events)] if polyphonic else []
        )
    continuation_states = _continuing_spanners_by_cell(cells)
    start = 0
    measures_per_system = style.measures_per_system
    fixed_plan = (
        _fixed_system_plan(cells, style, measures_per_system)
        if measures_per_system
        else []
    )
    ends = (
        [end for end, _widths in fixed_plan]
        if measures_per_system
        else _optimal_system_ends(cells, style)
    )
    for row_index, end in enumerate(ends):
        row = cells[start:end]
        widths = (
            fixed_plan[row_index][1]
            if measures_per_system
            else _system_widths(row, style, fill=end != len(cells))
        )
        layouts = _cached_system_part_layouts(
            layout_cache,
            row,
            widths,
            style,
            part_keys,
            part_groups=part_groups or [],
            brace_starts=brace_starts,
            part_names=part_names if row_index == 0 else None,
            ending_spans_by_part=ending_spans_by_part,
            show_measure_numbers=show_measure_numbers,
        )
        system = _System(
            row,
            widths,
            0.0,
            force_page_before=bool(row and row[0].forced_page),
            parts=[replace(part) for part in layouts],
            continuing_spanners=continuation_states[start],
        )
        _pack_system_parts(
            system, style, part_groups or [], show_measure_numbers=show_measure_numbers
        )
        systems.append(system)
        start = end
    return systems


def _system_part_layouts(
    cells: list[_Cell],
    widths: list[float],
    style: PublicationStyle,
    part_keys: list[list[LaneKey]],
    *,
    part_groups: list[tuple[int, int]] | None = None,
    brace_starts: tuple[int, ...] = (),
    part_names: dict[int, str] | None = None,
    ending_spans_by_part: list[list[EndingSpan]] | None = None,
    show_measure_numbers: bool = True,
) -> list[_PartLayout]:
    layouts: list[_PartLayout] = []
    starts_with_repeat = any(
        m is not None and m.repeat_start for m in cells[0].measures
    )
    bracketed = {
        start
        for start, end in part_groups or ()
        if end - start > 1 or len(part_keys[start]) > 1
    }
    connector, stem_x, _ = _opening_geometry(
        style,
        len(part_keys) > 1 or bool(bracketed),
        bool(bracketed),
        starts_with_repeat,
        has_brace=bool(brace_starts),
    )
    label_left = max(1.0, style.margin_left, connector + style.stroke_width / 2 + 2.0)
    for index, keys in enumerate(part_keys):
        measures = [
            (cell.measures[index], width)
            for cell, width in zip(cells, widths, strict=True)
            if index < len(cell.measures) and cell.measures[index] is not None
        ]
        pitch_overrides = {
            cell.index: overrides
            for cell, width in zip(cells, widths, strict=True)
            if (
                overrides := _measure_low_octave_positions(
                    cell, index, width, style, keys
                )
            )
        }
        visual = []
        adjusted_pitches = {}
        for cell in cells:
            if index >= len(cell.measures) or (measure := cell.measures[index]) is None:
                continue
            events = _visual_events(measure)
            visual.extend(events)
            for event in events:
                rows = _event_pitch_override(pitch_overrides.get(cell.index), event)
                if rows is not None:
                    adjusted_pitches[id(event)] = rows
        offsets: dict[LaneKey, float] = {}
        previous_bottom = 0.0
        baseline = 0.0
        for rank, key in enumerate(keys):
            events = [event for event in visual if lane_key(event) == key]
            boxes = [
                measure_event_ink(
                    replace(event, lyric=None),
                    style,
                    pitch_rows=adjusted_pitches.get(id(event)),
                )
                for event in events
            ]
            top = min((box.top for box in boxes), default=-29.0)
            bottom = max((box.bottom for box in boxes), default=14.0)
            if any(event.slur_start or event.slur_stop for event in events):
                top -= max(30.0, style.slur_height) + style.spanner_base_clearance
            if any(
                event.slide_start
                or event.slide_stop
                or event.trill_start
                or event.trill_stop
                for event in events
            ):
                top -= _slide_above_reserve(style)
            if any(event.tie_start or event.tie_stop for event in events):
                top -= style.note_size * 0.60
            rhythm = [
                event for event in events if _rhythm_line_count(event) or event.beams
            ]
            if rhythm:
                levels = max(
                    max(
                        _rhythm_line_count(event),
                        max(
                            (int(b.number) for b in event.beams if b.number.isdigit()),
                            default=0,
                        ),
                    )
                    for event in rhythm
                )
                bottom = max(
                    bottom,
                    max(_rhythm_line_offset(event, style) for event in rhythm)
                    + max(0, levels - 1) * style.rhythm_line_level_step
                    + style.stroke_width,
                )
            top -= max((_tuplet_reserve(event, style) for event in events), default=0.0)
            if rank:
                safe_distance = previous_bottom - top + style.voice_clearance
                baseline += (
                    max(0.0, safe_distance) + style.voice_row_gap
                    if style.measures_per_system or style.voice_gap_is_absolute
                    else max(style.voice_row_gap, safe_distance)
                )
            offsets[key] = baseline
            previous_bottom = bottom
        text_offset = max(offsets.values(), default=0.0)
        compact = len(part_keys) > 1
        bar_top = 14.0
        bar_bottom = style.event_baseline + style.note_size * 0.4 if compact else 69.0
        for measure, _ in measures:
            groups = (
                [
                    [e for e in _visual_events(measure) if lane_key(e) == key]
                    for key in keys
                ]
                if keys
                else [_visual_events(measure)]
            )
            for events in groups:
                if not events:
                    continue
                offset = offsets.get(lane_key(events[0]), 0.0)
                top, bottom = _measure_bar_offsets(
                    _lane_probe(measure, events), style, compact=compact
                )
                bar_top = min(bar_top, top + offset)
                bar_bottom = max(bar_bottom, bottom + offset)
        top_ink = min(
            (
                style.event_baseline
                + offsets.get(lane_key(e), 0.0)
                + measure_event_ink(e, style).top
                - _tuplet_reserve(e, style)
                for e in visual
            ),
            default=14.0,
        )
        annotation_top = math.inf
        repeat_number_baselines: dict[int, float] = {}
        if show_measure_numbers and index == 0:
            previous_repeat_end = False
            for cell in cells:
                if not cell.measures or (measure := cell.measures[0]) is None:
                    previous_repeat_end = False
                    continue
                _, ink_top, _, ink_bottom = font_registry().ink_bounds(
                    str(measure.display_number),
                    style.measure_number_size,
                    style.score_label_weight,
                )
                baseline = _measure_number_baseline(style)
                if previous_repeat_end or measure.repeat_start:
                    baseline = min(
                        baseline,
                        bar_top
                        - _barline_stroke(style) * _BARLINE_THICK_RATIO / 2
                        - style.event_clearance
                        - ink_bottom,
                    )
                    repeat_number_baselines[cell.index] = baseline
                previous_repeat_end = measure.repeat_end
                annotation_top = min(annotation_top, baseline + ink_top)
        annotation_labels: list[tuple[str, float]] = []
        annotation_labels.extend(
            (
                f"*{max(1, int(getattr(measure, 'repeat_count', 1) or 1))}",
                style.measure_number_size,
            )
            for measure, _width in measures
            if max(1, int(getattr(measure, "repeat_count", 1) or 1)) > 1
        )
        if index == 0:
            annotation_labels.extend(
                (f"♩={measure.tempo}", style.annotation_size)
                for measure, _width in measures
                if measure.tempo is not None
            )
        for label, font_size in annotation_labels:
            _left, ink_top, _right, _bottom = font_registry().ink_bounds(
                label, font_size, style.score_label_weight
            )
            annotation_top = min(annotation_top, -9.0 + ink_top)
        for measure, _width in measures:
            if measure.multi_rest_count > 1:
                _, ink_top, _, _ = font_registry().ink_bounds(
                    str(measure.multi_rest_count),
                    style.note_size,
                    style.note_font_weight,
                    font=style.note_font_face,
                )
                top_ink = min(
                    top_ink, _multi_rest_axis(style) - style.note_size * 0.395 + ink_top
                )
        if style.measures_per_system:
            top_ink = min(top_ink, annotation_top)
        ending_bracket_offset = 22.0
        first_index = cells[0].index
        last_index = cells[-1].index
        part_spans = (
            [
                span
                for span in ending_spans_by_part[index]
                if span.stop >= first_index and span.start <= last_index
            ]
            if ending_spans_by_part is not None and index < len(ending_spans_by_part)
            else []
        )
        if part_spans:
            content_top = top_ink
            for event in visual:
                event_top = (
                    style.event_baseline
                    + offsets.get(lane_key(event), 0.0)
                    + measure_event_ink(event, style).top
                )
                if event.slur_start or event.slur_stop:
                    event_top -= (
                        max(30.0, style.slur_height) + style.spanner_base_clearance
                    )
                elif event.tie_start or event.tie_stop:
                    event_top -= style.note_size * 0.60
                if (
                    event.slide_start
                    or event.slide_stop
                    or event.trill_start
                    or event.trill_stop
                ):
                    event_top -= _slide_above_reserve(style)
                event_top -= _tuplet_reserve(event, style)
                content_top = min(content_top, event_top)
            content_top = min(content_top, annotation_top)
            ending_bracket_offset = max(
                22.0,
                style.ending_hook_depth + style.ending_clearance - content_top,
            )
            label_ink_top = min(
                font_registry().ink_bounds(
                    ending_display_label(span.number), style.annotation_size
                )[1]
                for span in part_spans
            )
            ending_top = -ending_bracket_offset - style.ending_label_gap + label_ink_top
            top_ink = min(top_ink, ending_top)
        label = None
        if (
            (len(part_keys) > 1 or len(offsets) > 1)
            and part_names
            and (name := part_names.get(index))
        ):
            label_edge = (
                connector - _staff_brace_offset(style)
                if index in brace_starts
                else stem_x
                if index in bracketed
                else connector
            )
            name_x = label_edge - 6.0
            advance = font_registry().measure(
                name, style.part_name_size, 500, font="sans"
            )
            size = style.part_name_size * min(
                1.0, max(0.0, name_x - 4.0) / max(1.0, advance)
            )
            if size >= 0.6 * style.part_name_size:
                label = _PartLabel(name, size)
            else:
                available = (
                    min(style.page_width - 1.0, style.page_width - style.margin_right)
                    - label_left
                )
                lines = _wrap_title(name, available, style.part_name_size, "part-name")
                label_bottom = min(
                    top_ink,
                    annotation_top,
                    bar_top
                    - max(
                        style.stroke_width,
                        _barline_stroke(style) * _BARLINE_THICK_RATIO,
                    )
                    / 2,
                )
                if any(e.slur_start or e.slur_stop for e in visual):
                    label_bottom -= (
                        max(30.0, style.slur_height) + style.spanner_base_clearance
                    )
                if any(
                    e.slide_start or e.slide_stop or e.trill_start or e.trill_stop
                    for e in visual
                ):
                    label_bottom -= _slide_above_reserve(style)
                level = []
                for line in reversed(lines):
                    _, ink_top, _, ink_bottom = font_registry().ink_bounds(
                        line, style.part_name_size, 500, font="sans"
                    )
                    baseline = label_bottom - style.event_clearance - ink_bottom
                    level.append((line, baseline))
                    label_bottom = baseline + ink_top
                top_ink = min(top_ink, label_bottom)
                label = _PartLabel(
                    name, style.part_name_size, tuple(reversed(level)), label_left
                )
        ordinary_sections = _voice_bar_sections(offsets, visual, style)
        ordinary_span = (
            (ordinary_sections[0][0], ordinary_sections[-1][1])
            if ordinary_sections
            else _ordinary_bar_span(bar_top, bar_bottom, style.event_baseline, style)
        )
        layouts.append(
            _PartLayout(
                lanes=offsets,
                bar_top=bar_top,
                bar_bottom=bar_bottom,
                text_offset=text_offset,
                top_ink=top_ink,
                ending_bracket_offset=ending_bracket_offset,
                repeat_number_baselines=repeat_number_baselines,
                pitch_overrides=pitch_overrides,
                name=label,
                end_bar_sections=ordinary_sections,
                ordinary_bar_span=ordinary_span,
            )
        )
    return layouts


def _pack_system_parts(
    system: _System,
    style: PublicationStyle,
    groups: list[tuple[int, int]],
    *,
    show_measure_numbers: bool,
) -> None:
    """Pack the parts and the system around the same visible envelopes."""
    bounds = [
        _part_vertical_envelope(
            system, index, style, show_measure_numbers=show_measure_numbers
        )
        for index in range(len(system.parts))
    ]
    if not bounds:
        return
    for index, part in enumerate(system.parts):
        top, bottom = bounds[index]
        part.attributes, top = _system_measure_attribute_rows(system, index, style, top)
        bounds[index] = (top, bottom)
        part.offset = 0.0
        if index:
            previous = system.parts[index - 1]
            same_group = any(start <= index - 1 < end - 1 for start, end in groups)
            clearance = style.stroke_width * 2 if same_group else style.note_size * 0.25
            gap = style.part_gap
            if (
                same_group
                and not style.part_gap_is_absolute
                and not style.measures_per_system
            ):
                gap = min(gap, 8.0)
            part.offset = (
                previous.offset + max(0.0, bounds[index - 1][1] - top) + clearance + gap
            )
        part.top_ink = top
        part.height = max(0.0, bottom)
    top = min(
        part.offset + box[0] for part, box in zip(system.parts, bounds, strict=True)
    )
    bottom = max(
        part.offset + box[1] for part, box in zip(system.parts, bounds, strict=True)
    )
    system.top_reserve = -top
    system.height = bottom - top
    system.vertical = _system_vertical_metrics(system, style, top, bottom)


def _part_vertical_envelope(
    system: _System,
    part_index: int,
    style: PublicationStyle,
    *,
    show_measure_numbers: bool,
) -> tuple[float, float]:
    """Visible staff envelope, relative to its origin; no legacy row reserves."""
    part = system.parts[part_index]
    top = math.inf
    bottom = -math.inf
    bar_stroke = (
        max(style.stroke_width, _barline_stroke(style) * _BARLINE_THICK_RATIO) / 2
    )
    staff_y = 0.0
    arc_continues = any(
        (part_index, kind) in system.continuing_spanners for kind in ("slur", "tie")
    )
    if (part_index, "slur") in system.continuing_spanners:
        top = min(
            top,
            staff_y
            + style.event_baseline
            - 20.0
            - max(30.0, style.slur_height)
            - style.spanner_base_clearance,
        )
    if (part_index, "slide") in system.continuing_spanners:
        top = min(
            top,
            staff_y + style.event_baseline - 20.0 - _slide_above_reserve(style),
        )
    if (part_index, "trill") in system.continuing_spanners:
        top = min(
            top,
            staff_y + style.event_baseline - 20.0 - _slide_above_reserve(style),
        )
    if (part_index, "tie") in system.continuing_spanners:
        top = min(top, staff_y + style.event_baseline - 20.0 - style.note_size * 0.60)
    top = min(
        top,
        staff_y + part.top_ink,
        staff_y + part.bar_top - bar_stroke,
    )
    bottom = max(bottom, staff_y + part.bar_bottom + bar_stroke)

    if part.name is not None and not part.name.above:
        _left, ink_top, _right, ink_bottom = font_registry().ink_bounds(
            part.name.text, part.name.size, 500, font="sans"
        )
        baseline = staff_y + part.bar_top + part.name.size * 0.78
        top = min(top, baseline + ink_top)
        bottom = max(bottom, baseline + ink_bottom)

    for cell, width in zip(system.cells, system.widths, strict=True):
        if part_index >= len(cell.measures):
            continue
        measure = cell.measures[part_index]
        if measure is None:
            continue
        pitch_overrides = part.pitch_overrides.get(cell.index)

        annotation_labels: list[tuple[str, float]] = []
        if show_measure_numbers and part_index == 0:
            annotation_labels.append(
                (str(measure.display_number), style.measure_number_size)
            )
        repeat_count = max(1, int(getattr(measure, "repeat_count", 1) or 1))
        if repeat_count > 1:
            annotation_labels.append((f"*{repeat_count}", style.measure_number_size))
        if part_index == 0 and measure.tempo is not None:
            annotation_labels.append((f"♩={measure.tempo}", style.annotation_size))
        for label, font_size in annotation_labels:
            _left, ink_top, _right, ink_bottom = font_registry().ink_bounds(
                label, font_size, style.score_label_weight
            )
            baseline = (
                -9.0
                if label.startswith(("*", "♩"))
                else part.repeat_number_baselines.get(
                    cell.index, _measure_number_baseline(style)
                )
            )
            top = min(top, staff_y + baseline + ink_top)
            bottom = max(bottom, staff_y + baseline + ink_bottom)

        visual_events = _visual_events(measure)
        active_text_offset = _active_lane_offset(visual_events, part.lanes)
        for event in visual_events:
            lane_offset = part.lanes.get(lane_key(event), 0.0)
            subtext_offset = max(0.0, active_text_offset - lane_offset)
            event_baseline = staff_y + style.event_baseline + lane_offset
            pitch_rows = _event_pitch_override(pitch_overrides, event)
            box = measure_event_ink(
                event, style, subtext_offset=subtext_offset, pitch_rows=pitch_rows
            )
            top = min(top, event_baseline + box.top - _tuplet_reserve(event, style))
            bottom = max(bottom, event_baseline + box.bottom)
            if event.slur_start or event.slur_stop:
                top = min(
                    top,
                    event_baseline
                    + box.top
                    - style.spanner_base_clearance
                    - style.note_size * 1.2
                    - 1.0
                    - (
                        _tuplet_layer_gap(event.tuplet_count or 3, style)
                        if _event_tuplet_spans(event)
                        else 0.0
                    ),
                )
            if (
                event.slide_start
                or event.slide_stop
                or event.trill_start
                or event.trill_stop
            ):
                top = min(
                    top,
                    event_baseline + box.top - _slide_above_reserve(style) - 1.0,
                )
            if arc_continues or event.tie_start or event.tie_stop:
                top = min(top, event_baseline + box.top - style.note_size * 0.60)

        text_y = staff_y + part.text_offset
        for layout in _measure_text_layout(
            measure, 0.0, width, text_y, style, pitch_overrides=pitch_overrides
        ):
            top = min(top, layout.bbox.y)
            bottom = max(bottom, layout.bbox.y + layout.bbox.height)
    return top, bottom


def _system_vertical_metrics(
    system: _System, style: PublicationStyle, top: float, bottom: float
) -> _SystemVerticalMetrics:
    first_part = system.parts[0]
    active_lanes = {
        lane_key(event)
        for cell in system.cells
        if cell.measures and cell.measures[0] is not None
        for event in _visual_events(cell.measures[0])
    }
    first_lane_offset = next(
        (offset for key, offset in first_part.lanes.items() if key in active_lanes),
        0.0,
    )
    baseline = first_part.offset + style.event_baseline + first_lane_offset
    return _SystemVerticalMetrics(baseline - top, baseline - top, bottom - baseline)


def _vertical_metrics(
    system: _System, style: PublicationStyle
) -> _SystemVerticalMetrics:
    if system.vertical is not None:
        return system.vertical
    baseline_offset = min(style.event_baseline, system.height)
    return _SystemVerticalMetrics(
        baseline_offset,
        baseline_offset,
        max(0.0, system.height - baseline_offset),
    )


def _boundary_penalties(cells: list[_Cell], style: PublicationStyle) -> list[float]:
    """Track spans through every measure, matching the drawing stop/start order."""
    penalties = [0.0]
    active: dict[tuple[int, LaneKey, str], bool] = {}
    for cell in cells:
        penalty = 0.0
        for part, measure in enumerate(cell.measures):
            if measure is None:
                continue
            last_lyric = None
            for event in measure.events:
                for kind in ("slur", "tie", "slide", "trill"):
                    key = (part, lane_key(event), kind)
                    if getattr(event, f"{kind}_stop"):
                        active[key] = False
                    if getattr(event, f"{kind}_start"):
                        active[key] = True
                if event.lyric:
                    last_lyric = event.lyric
            if last_lyric and not last_lyric.rstrip().endswith(
                tuple("。，；！？.,;!?")
            ):
                penalty += style.lyric_break_penalty
        penalty += sum(
            style.slur_break_penalty
            if kind in {"slur", "trill"}
            else style.tie_break_penalty
            for (_, _lane, kind), opened in active.items()
            if opened
        )
        penalties.append(penalty)
    return penalties


def _system_widths(
    row: list[_Cell], style: PublicationStyle, *, fill: bool
) -> list[float]:
    minimum = [cell.minimum_width or cell.width for cell in row]
    natural = [max(low, cell.width) for cell, low in zip(row, minimum, strict=True)]
    total_min = sum(minimum)
    if total_min > style.content_width + 1e-6:
        number = (
            row[0].measures[0].display_number
            if row and row[0].measures and row[0].measures[0]
            else (row[0].index + 1 if row else 1)
        )
        raise RenderError(
            f"第 {number} 小节符号超出页面可用宽度，请缩小音符字号或左右页边距"
        )
    total = sum(natural)
    target = (
        style.content_width
        if fill or total >= style.content_width * style.last_line_fill_threshold
        else total
    )
    return _distribute_widths(minimum, natural, target, style)


def _distribute_widths(
    minimum: list[float], natural: list[float], target: float, style: PublicationStyle
) -> list[float]:
    total_min = sum(minimum)
    total = sum(natural)
    if target < total:
        elasticity = total - total_min
        ratio = (target - total_min) / elasticity if elasticity else 0.0
        return [
            low + ratio * (ideal - low)
            for low, ideal in zip(minimum, natural, strict=True)
        ]
    weights = [max(1.0, ideal - 2 * style.barline_gutter) for ideal in natural]
    return [
        ideal + (target - total) * weight / sum(weights)
        for ideal, weight in zip(natural, weights, strict=True)
    ]


def _initial_fixed_system_ends(
    cells: list[_Cell], style: PublicationStyle, measures_per_system: int
) -> list[int]:
    """Prefer the requested count; fewer bars only when hard widths cannot fit."""
    ends = []
    start = 0
    while start < len(cells):
        end = start
        width = 0.0
        while end < min(start + measures_per_system, len(cells)):
            cell = cells[end]
            if end > start and (cell.forced_system or cell.forced_page):
                break
            minimum = cell.minimum_width or cell.width
            if width + minimum > style.content_width + 1e-6:
                if end == start:
                    _system_widths([cell], style, fill=True)
                break
            width += minimum
            end += 1
        ends.append(end)
        start = end
    return ends


def _fixed_system_plan(
    cells: list[_Cell], style: PublicationStyle, count: int
) -> list[tuple[int, list[float]]]:
    """Align cells to shared columns where that preserves the feasible rows."""
    ends = _initial_fixed_system_ends(cells, style, count)
    columns: list[list[_Cell]] = [[] for _ in range(count)]
    start = 0
    for end in ends:
        for index, cell in enumerate(cells[start:end]):
            columns[index].append(cell)
        start = end
    minimum = [
        max((cell.minimum_width or cell.width for cell in column), default=0.0)
        for column in columns
    ]
    if sum(minimum) <= style.content_width + 1e-6:
        fallback = sum(cell.width for cell in cells) / max(1, len(cells))
        natural = [
            max(
                minimum[index],
                sum(cell.width for cell in column) / len(column)
                if column
                else fallback,
            )
            for index, column in enumerate(columns)
        ]
        template = _distribute_widths(minimum, natural, style.content_width, style)
        result = []
        start = 0
        for end in ends:
            result.append((end, template[: end - start]))
            start = end
        return result

    # A fixed grid can guide alignment but cannot consume an extra column and
    # force a break when the bars fit at their actual widths.
    column_width = style.content_width / count
    result = []
    start = 0
    for end in ends:
        row = cells[start:end]
        natural_end = (
            end == len(cells) or cells[end].forced_system or cells[end].forced_page
        )
        if (len(row) == count or natural_end) and all(
            (cell.minimum_width or cell.width) <= column_width + 1e-6 for cell in row
        ):
            widths = [column_width] * len(row)
        else:
            widths = _system_widths(
                row, style, fill=len(row) == count or not natural_end
            )
        result.append((end, widths))
        start = end
    return result


def _optimal_system_ends(cells: list[_Cell], style: PublicationStyle) -> list[int]:
    """Shortest path over feasible rows; width bounds keep candidates local."""
    count = len(cells)
    penalties = _boundary_penalties(cells, style)
    costs = [math.inf] * (count + 1)
    following = [count] * count
    costs[count] = 0.0
    for start in range(count - 1, -1, -1):
        width = 0.0
        minimum = 0.0
        for end in range(start + 1, count + 1):
            if end > start + 1 and (
                cells[end - 1].forced_system or cells[end - 1].forced_page
            ):
                break
            width += cells[end - 1].width
            minimum += cells[end - 1].minimum_width
            if minimum > style.content_width + 1e-6 and end > start + 1:
                break
            ratio = width / style.content_width
            if ratio > style.max_system_overflow_ratio and end > start + 1:
                break
            ragged_last = end == count and ratio < style.last_line_fill_threshold
            badness = 0.0 if ragged_last else abs(1.0 - ratio) ** 3 * 1000.0
            if end - start == 1 and count > 1 and ratio < 0.6:
                badness += style.singleton_system_penalty
            forced = end < count and (
                cells[end].forced_system or cells[end].forced_page
            )
            if end < count and not forced:
                badness += penalties[end]
            total = badness + costs[end]
            if total < costs[start]:
                costs[start] = total
                following[start] = end
    ends = []
    start = 0
    while start < count:
        start = following[start]
        ends.append(start)
    return ends


def _page_layout_features(
    systems: list[_System], *, fixed_layout: bool
) -> tuple[str, ...]:
    features: set[str] = set()
    if len(systems) > 1:
        features.add("systems")
    for system in systems:
        if len(system.parts) > 1:
            features.add("parts")
        if any(len(part.lanes) > 1 for part in system.parts):
            features.add("voices")
        for cell, width in zip(system.cells, system.widths, strict=True):
            if cell.spacing is not None:
                has_room = width > cell.minimum_width + 1e-6
                # Automatic layout can allocate a larger measure at another setting.
                if cell.spacing.has_short_note_gaps and (has_room or not fixed_layout):
                    features.add("short-notes")
                if cell.spacing.has_beat_gaps and has_room:
                    features.add("beat-gaps")
            for measure in cell.measures:
                if measure is None:
                    continue
                if any(_rhythm_line_count(event) for event in measure.events):
                    features.add("beams")
                for block in _measure_text_blocks(measure):
                    if block.role == "lyric":
                        features.add("lyrics")
                        if (block.lyric_verse or 1) > 1:
                            features.add("lyric-verses")
    return tuple(sorted(features))


def _pagination_limits(style: PublicationStyle) -> tuple[float, float]:
    # Page number baseline is shared with _page_chrome. Use actual ink height,
    # not the baseline, and never spend the tolerance inside the footer band.
    _, ink_top, _, _ = font_registry().ink_bounds("0123456789", style.annotation_size)
    footer_top = style.page_height - 24 + ink_top - style.footer_clearance
    return (
        style.content_bottom + max(0.0, style.pagination_bottom_allowance),
        min(style.page_height - style.footer_reserved, footer_top),
    )


def _pagination_bottom(style: PublicationStyle) -> float:
    return min(_pagination_limits(style))


def _fixed_systems_height(
    page_systems: list[_System],
    style: PublicationStyle,
    pitch: float,
) -> float:
    if not page_systems:
        return 0.0
    first = _vertical_metrics(page_systems[0], style)
    last = _vertical_metrics(page_systems[-1], style)
    return (
        first.above + sum(_fixed_page_pitches(page_systems, style, pitch)) + last.below
    )


def _fixed_pair_pitch(
    left: _System, right: _System, style: PublicationStyle, minimum: float
) -> float:
    return max(
        minimum,
        _vertical_metrics(left, style).below
        + style.system_clearance
        + _vertical_metrics(right, style).above,
    )


def _paginate(
    systems: list[_System],
    style: PublicationStyle,
    *,
    show_title: bool,
    fixed_pitch: float | None = None,
    compact: bool = False,
) -> list[list[_System]]:
    """Minimize page count, breaking ties at the latest feasible row."""
    if not systems:
        return [[]]

    reserves: list[float] = []
    if fixed_pitch is None:
        heights = [system.height for system in systems]
        added_heights = [style.system_clearance + height for height in heights[1:]]
    else:
        metrics = [_vertical_metrics(system, style) for system in systems]
        pitches = _fixed_page_pitches(systems, style, fixed_pitch)
        heights = [metric.above + metric.below for metric in metrics]
        # Appending a row replaces the previous last row's descent.
        added_heights = [
            pitch + right.below - left.below
            for pitch, left, right in zip(
                pitches, metrics[:-1], metrics[1:], strict=True
            )
        ]
        if compact:
            reserves = _fixed_gap_reserves(systems, style, pitches)

    count = len(systems)
    bottom = _pagination_bottom(style)
    page_counts = [count + 1] * count + [0]
    next_breaks = [0] * count
    for start in range(count - 1, -1, -1):
        available = bottom - _page_system_top(
            style, first_page=start == 0 and show_title
        )
        height = heights[start]
        reserve = 0.0
        for last in range(start, count):
            if last > start:
                if systems[last].force_page_before:
                    break
                height += added_heights[last - 1]
                if reserves:
                    reserve += reserves[last - 1]
            # Only the existing optical spacing reserve can be reclaimed.
            if height - min(reserve, 0.5 * style.note_size) > available + 1e-6:
                break
            end = last + 1
            candidate_count = 1 + page_counts[end]
            if candidate_count <= page_counts[start]:
                page_counts[start] = candidate_count
                next_breaks[start] = end

    if page_counts[0] > count:
        raise RenderError("单个谱表系统超出页面可用高度，请缩小谱面或增大页面")
    pages = []
    start = 0
    while start < count:
        end = next_breaks[start]
        pages.append(systems[start:end])
        start = end
    return pages


def _minimum_system_pitch(style: PublicationStyle) -> float:
    return 0.0 if style.system_gap_is_absolute else style.note_size * 1.8


def _solve_fixed_pagination(
    systems: list[_System], style: PublicationStyle, *, show_title: bool
) -> tuple[float, list[list[_System]]]:
    """Paginate with the same local pair distances used by drawing."""
    minimum = _minimum_system_pitch(style)
    pages = _paginate(systems, style, show_title=show_title, fixed_pitch=minimum)
    if style.balance_systems and not style.system_gap_is_absolute and len(pages) > 1:
        compact_pages = _paginate(
            systems, style, show_title=show_title, fixed_pitch=minimum, compact=True
        )
        if len(compact_pages) < len(pages):
            return minimum, compact_pages
    return minimum, pages


def _fixed_page_pitches(
    page_systems: list[_System], style: PublicationStyle, base_pitch: float
) -> list[float]:
    return [
        _fixed_pair_pitch(left, right, style, base_pitch)
        for left, right in zip(page_systems, page_systems[1:])
    ]


def _fixed_gap_reserves(
    systems: list[_System], style: PublicationStyle, distances: list[float]
) -> list[float]:
    # Only the automatic baseline/optical reserve may yield. Preserve both ink
    # envelopes and the complete user gap, even on the most compressed page.
    return [
        min(
            style.note_size * 0.2,
            max(
                0.0,
                distance
                - _vertical_metrics(left, style).below
                - _vertical_metrics(right, style).above
                - style.system_clearance,
            ),
        )
        for left, right, distance in zip(
            systems[:-1], systems[1:], distances, strict=True
        )
    ]


def _balanced_extra(used: float, available: float, gaps: int, cap: float) -> float:
    if gaps < 2 or available <= 0 or used >= available:
        return 0.0
    fullness = min(1.0, max(0.0, (used / available - 0.35) / 0.25))
    # Leave some slack unallocated so increasing the requested gap still moves rows.
    return min(cap, 0.75 * fullness * (available - used) / gaps)


def _fixed_draw_pitches(
    systems: list[_System],
    style: PublicationStyle,
    pitch: float,
    *,
    first_page: bool,
    fit_content_height: bool,
) -> list[float]:
    distances = _fixed_page_pitches(systems, style, pitch)
    if (
        not distances
        or not style.balance_systems
        or style.max_system_fill_extra == 0
        or fit_content_height
    ):
        return distances
    available = _pagination_bottom(style) - _page_system_top(
        style, first_page=first_page
    )
    used = (
        _vertical_metrics(systems[0], style).above
        + sum(distances)
        + _vertical_metrics(systems[-1], style).below
    )
    cap = min(style.max_system_fill_extra, 0.55 * min(distances))
    slack = available - used
    page_reserve = 0.5 * style.note_size
    if slack < page_reserve:
        reserves = _fixed_gap_reserves(systems, style, distances)
        total = sum(reserves)
        reserve = min(total, page_reserve)
        if reserve and slack < reserve:
            # Blend the usual page fill into the maximum safe compression.
            # Drawing every near-full page flush would cancel slider changes.
            edge_extra = _balanced_extra(
                available - reserve, available, len(distances), cap
            )
            edge_slack = reserve - len(distances) * edge_extra
            remaining = edge_slack * max(0.0, (slack + reserve) / (2 * reserve))
            adjustment = slack - remaining
            if adjustment < 0:
                fraction = min(reserve, -adjustment) / total
                return [
                    d - fraction * r for d, r in zip(distances, reserves, strict=True)
                ]
            return [d + adjustment / len(distances) for d in distances]
    extra = _balanced_extra(used, available, len(distances), cap)
    return [d + extra for d in distances]


def _page_system_gap(
    page_systems: list[_System],
    style: PublicationStyle,
    *,
    page_index: int,
    page_count: int,
    show_title: bool,
    fit_content_height: bool,
) -> float:
    """Return one justified gap for this page without changing system content."""
    base_gap = style.system_clearance
    if fit_content_height or not style.balance_systems or len(page_systems) <= 1:
        return base_gap
    available = _pagination_bottom(style) - _page_system_top(
        style, first_page=page_index == 0 and show_title
    )
    used = sum(system.height for system in page_systems)
    used += (len(page_systems) - 1) * base_gap
    return base_gap + _balanced_extra(
        used, available, len(page_systems) - 1, style.max_system_fill_extra
    )


def _page_system_top(style: PublicationStyle, *, first_page: bool) -> float:
    header = (
        style.first_system_header_height
        if first_page
        else style.continuation_system_header_height
    )
    return style.margin_top + header


def _page_system_positions(
    systems: list[_System],
    style: PublicationStyle,
    *,
    page_index: int,
    page_count: int,
    show_title: bool,
    fixed_pitch: float | None,
    fit_content_height: bool = False,
) -> tuple[list[float], float]:
    """Return the drawing origins and the bottom of the last system's envelope."""
    first_page = page_index == 0 and show_title
    top = _page_system_top(style, first_page=first_page)
    if not systems:
        return [], top

    origins: list[float] = []
    if fixed_pitch is not None:
        metrics = [_vertical_metrics(system, style) for system in systems]
        baseline = top + metrics[0].above
        pitches = _fixed_draw_pitches(
            systems,
            style,
            fixed_pitch,
            first_page=first_page,
            fit_content_height=fit_content_height,
        )
        for metric, pitch in zip(metrics, [*pitches, 0.0], strict=True):
            origins.append(baseline - metric.baseline_offset)
            baseline += pitch
        return origins, baseline + metrics[-1].below

    gap = _page_system_gap(
        systems,
        style,
        page_index=page_index,
        page_count=page_count,
        show_title=show_title,
        fit_content_height=fit_content_height,
    )
    for system in systems:
        origins.append(top)
        top += system.height + gap
    return origins, origins[-1] + systems[-1].height


def _ink_width(text: str, size: float, cls: str) -> float:
    left, _, right, _ = font_registry().ink_bounds(
        text, size, publication_text_weight(cls), font=publication_text_font(cls)
    )
    return right - left


def _fitting_prefix(
    text: str, width: float, size: float, cls: str, suffix: str = ""
) -> int:
    low, high = 0, len(text) + 1
    while high - low > 1:
        middle = (low + high) // 2
        if _ink_width(text[:middle].rstrip() + suffix, size, cls) <= width:
            low = middle
        else:
            high = middle
    while 0 < low < len(text) and unicodedata.combining(text[low]):
        low -= 1
    return low


def _wrap_title(text: str, width: float, size: float, cls: str) -> list[str]:
    lines: list[str] = []
    for paragraph in text.splitlines() or [text]:
        pair = ""
        while _ink_width(paragraph, size, cls) > width:
            pair = paragraph
            count = _fitting_prefix(paragraph, width, size, cls)
            if not count:
                raise RenderError("标题字形超出页面可用宽度，请缩小标题字号或页边距")
            word_break = paragraph.rfind(" ", 0, count + 1)
            if word_break > count / 2:
                count = word_break
            lines.append(paragraph[:count].rstrip())
            paragraph = paragraph[count:].lstrip()
        if (
            pair
            and _ink_width(paragraph, size, cls)
            < _ink_width(lines[-1], size, cls) * 0.35
        ):
            lines[-1], paragraph = _balance_title_pair(
                pair, lines[-1], paragraph, width, size, cls
            )
        lines.append(paragraph)
    return lines


def _balance_title_pair(
    text: str, first: str, last: str, width: float, size: float, cls: str
) -> tuple[str, str]:
    """Move the last break earlier when wrapping leaves a very short tail."""
    best = abs(_ink_width(first, size, cls) - _ink_width(last, size, cls))
    lines = (first, last)
    for index in range(1, len(first)):
        previous, following = text[index - 1], text[index]
        if not (
            previous.isspace()
            or following.isspace()
            or unicodedata.east_asian_width(previous) in {"W", "F"}
            or unicodedata.east_asian_width(following) in {"W", "F"}
        ):
            continue
        left, right = text[:index].rstrip(), text[index:].lstrip()
        if not left or not right or unicodedata.combining(right[0]):
            continue
        if left[-1] in "（《「『【" or right[0] in "）》」』】、。，；：！？":
            continue
        a, b = _ink_width(left, size, cls), _ink_width(right, size, cls)
        if max(a, b) <= width and abs(a - b) < best:
            best, lines = abs(a - b), (left, right)
    return lines


def _bounded_text(
    cls: str,
    x: float,
    baseline: float,
    value: str,
    size: float,
    left: float,
    right: float,
    *,
    anchor: Literal["start", "middle", "end"] = "start",
    attrs: dict[str, str | float | int] | None = None,
    weight: int | None = None,
) -> SceneNode:
    registry = font_registry()
    weight = weight if weight is not None else publication_text_weight(cls)
    font = publication_text_font(cls)
    ink_left, _, ink_right, _ = registry.ink_bounds(value, size, weight, font=font)
    advance = registry.measure(value, size, weight, font=font)
    offset = advance / 2 if anchor == "middle" else advance if anchor == "end" else 0.0
    x = max(left - ink_left + offset, min(x, right - ink_right + offset))
    return _text(
        cls, x, baseline, value, size, anchor=anchor, attrs=attrs, weight=weight
    )


def _score_meta_block(
    score: JianpuScore,
    style: PublicationStyle,
    left: float,
    right: float,
    top: float,
) -> tuple[SceneNode, float]:
    """Place key and stacked meter on one line and tempo below."""
    registry = font_registry()
    font = style.note_font_face
    weight = style.score_label_weight
    key = f"1={score.target_key}"
    numerator = str(score.beats)
    denominator = str(score.beat_type)
    tempo = f"♩ = {score.tempo or DEFAULT_TEMPO}"
    meter_ratio = 0.72
    key_advance = registry.measure(key, 1.0, weight, font=font)
    meter_advance = max(
        registry.measure(value, meter_ratio, weight, font=font)
        for value in (numerator, denominator)
    )
    tempo_advance = registry.measure(tempo, 1.0, weight, font=font)
    unit_width = max(key_advance + meter_advance + 0.44, tempo_advance)
    size = min(style.meta_size, max(1.0, right - left - 2.0) / unit_width)
    meter_size = size * meter_ratio
    line_width = min(style.stroke_width * 0.65, meter_size * 0.14)
    gap = meter_size * 0.08
    num_left, num_top, num_right, num_bottom = registry.ink_bounds(
        numerator, meter_size, weight, font=font
    )
    den_left, den_top, den_right, den_bottom = registry.ink_bounds(
        denominator, meter_size, weight, font=font
    )
    key_left, key_top, key_right, key_bottom = registry.ink_bounds(
        key, size, weight, font=font
    )
    meter_width = max(num_right - num_left, den_right - den_left) + 2 * gap
    meter_x = left + key_right - key_left + size * 0.26
    meter_center = meter_x + meter_width / 2
    bar_y = top + num_bottom - num_top + gap + line_width / 2
    den_y = bar_y + line_width / 2 + gap - den_top
    key_y = bar_y - (key_top + key_bottom) / 2
    tempo_left, tempo_top, _, _ = registry.ink_bounds(tempo, size, weight, font=font)
    tempo_y = max(key_y + key_bottom, den_y + den_bottom) + size * 0.26 - tempo_top
    children = [
        _text("score-key", left - key_left, key_y, key, size, font=font, weight=weight),
        _text(
            "score-meter-numerator",
            meter_center - (num_left + num_right) / 2,
            top - num_top,
            numerator,
            meter_size,
            font=font,
            weight=weight,
        ),
        _line(
            "score-meter-rule", meter_x, bar_y, meter_x + meter_width, bar_y, line_width
        ),
        _text(
            "score-meter-denominator",
            meter_center - (den_left + den_right) / 2,
            den_y,
            denominator,
            meter_size,
            font=font,
            weight=weight,
        ),
        _text(
            "score-tempo",
            left - tempo_left,
            tempo_y,
            tempo,
            size,
            font=font,
            weight=weight,
        ),
    ]
    bbox = _nodes_ink_bbox(children)
    if bbox is None:
        raise RenderError("无法计算谱首调号、拍号和速度的位置")
    return SceneNode(
        "g",
        {
            "class": "score-meta",
            "aria-label": f"{key}    {numerator}/{denominator}    {tempo.replace(' ', '')}",
            "data-bbox": bbox.as_data(),
            "data-font-weight": weight,
        },
        children=children,
    ), bbox.y + bbox.height


def _plan_page_headers(
    style: PublicationStyle,
    title: str,
    score: JianpuScore,
    *,
    show_title: bool,
) -> tuple[_PageHeaders, PublicationStyle]:
    if not show_title:
        return _PageHeaders(), style
    left = max(1.0, style.margin_left)
    right = min(style.page_width - 1.0, style.page_width - style.margin_right)
    top = style.margin_top
    title_width = right - left
    lines = _wrap_title(title, title_width, style.title_size, "score-title")
    title_bottom = top
    nodes: list[SceneNode] = []
    for index, line in enumerate(lines):
        cls = "score-title" if len(lines) == 1 else "score-title-line"
        _, ink_top, _, ink_bottom = font_registry().ink_bounds(
            line, style.title_size, 700
        )
        baseline = (
            max(top + 26.0, 1.0 - ink_top)
            if index == 0
            else title_bottom + style.title_size * 0.14 - ink_top
        )
        nodes.append(
            _bounded_text(
                cls,
                style.page_width / 2,
                baseline,
                line,
                style.title_size,
                left,
                right,
                anchor="middle",
            )
        )
        title_bottom = baseline + ink_bottom
    title_node = (
        nodes[0]
        if len(nodes) == 1
        else SceneNode(
            "g", {"class": "score-title", "aria-label": title}, children=nodes
        )
    )
    meta, meta_bottom = _score_meta_block(
        score, style, left, right, max(top + 52.0, title_bottom + 8.0)
    )
    first = (title_node, meta)
    first_height = max(style.title_block_height, meta_bottom - top + 5.0)

    continuation: tuple[SceneNode, ...] = ()
    continuation_height = style.continuation_header_height
    if title:
        cls = "continuation-title"
        label = " ".join(title.splitlines())
        if _ink_width(label, style.annotation_size, cls) > title_width:
            label = (
                label[
                    : _fitting_prefix(
                        label, title_width, style.annotation_size, cls, "…"
                    )
                ].rstrip()
                + "…"
            )
        _, ink_top, _, ink_bottom = font_registry().ink_bounds(
            label, style.annotation_size
        )
        y = max(top + 12.0, 1.0 - ink_top)
        continuation = (
            _bounded_text(
                cls,
                left,
                y,
                label,
                style.annotation_size,
                left,
                right,
                attrs={"aria-label": title},
            ),
        )
        continuation_height = max(continuation_height, y + ink_bottom - top + 3.0)
    return _PageHeaders(first, continuation), replace(
        style,
        title_block_height=first_height,
        continuation_header_height=continuation_height,
    )


def _page_chrome(
    scene: PublicationScene,
    style: PublicationStyle,
    headers: _PageHeaders,
    page_index: int,
    *,
    show_page_number: bool = True,
) -> None:
    scene.add(
        SceneNode(
            "rect",
            {
                "class": "page-background",
                "x": 0,
                "y": 0,
                "width": style.page_width,
                "height": style.page_height,
            },
        )
    )
    for node in headers.first if page_index == 0 else headers.continuation:
        scene.add(node)
    if show_page_number:
        scene.add(
            _text(
                "annotation page-number",
                style.page_width / 2,
                style.page_height - 24,
                str(page_index + 1),
                style.annotation_size,
                anchor="middle",
            )
        )


def _fixed_time_positions(
    events: list[Event],
    left: float,
    right: float,
    measure: Measure,
    style: PublicationStyle,
    *,
    common_shortest: Fraction | None = None,
) -> list[float] | None:
    if not events:
        return []
    resolved: list[Event] = []
    cursor = Fraction(0)
    for event in events:
        resolved.append(
            event if event.start is not None else replace(event, start=cursor)
        )
        cursor = (resolved[-1].start or Fraction(0)) + event.duration
    probe = replace(measure, events=resolved)
    profile = _spacing_profile([probe], style, common_shortest=common_shortest)
    positions = profile.positions(left, right)
    return [positions[event.start or Fraction(0)] for event in resolved]


def _event_positions(
    events: list[Event],
    left: float,
    right: float,
    measure: Measure,
    style: PublicationStyle,
    *,
    common_shortest: Fraction | None = None,
) -> list[float]:
    return (
        _fixed_time_positions(
            events, left, right, measure, style, common_shortest=common_shortest
        )
        or []
    )


def _draw_event(
    scene: PublicationScene,
    style: PublicationStyle,
    event: Event,
    x: float,
    y: float,
    note_index: int,
    *,
    right_limit: float | None = None,
    note_group: int | None = None,
    playback_tick: int | None = None,
    part_index: int = 0,
    subtext_offset: float = 0.0,
    content_bounds: tuple[float, float] | None = None,
    instrument_profile: InstrumentProfile = "general",
    pitch_rows: tuple[PitchLayout, ...] | None = None,
) -> tuple[_Anchor, bool]:
    if event.kind == "extension":
        return _draw_extension_event(
            scene,
            event,
            style,
            x,
            y,
            right_limit=right_limit,
            content_bounds=content_bounds,
        )
    pitched = event.kind == "note" and bool(event.pitches)
    token = event.source_token or _event_token(event)
    source_ids = list(
        dict.fromkeys(
            [
                *event.source_ids,
                *[pitch.source_id for pitch in event.pitches if pitch.source_id],
            ]
        )
    )
    event_layout = measure_event_layout(
        event, style, subtext_offset=subtext_offset, pitch_rows=pitch_rows
    )
    layout_box = event_layout.ink_box
    left, right, top, bottom = (
        layout_box.left,
        layout_box.right,
        layout_box.top,
        layout_box.bottom,
    )
    bbox = BBox(x + left, y + top, right - left, bottom - top)
    attrs: dict[str, str | float | int] = {
        "class": "playback-note source-anchor" if pitched else "source-anchor",
        "data-note-token": token,
        "data-source-ids": " ".join(source_ids),
        "data-bbox": bbox.as_data(),
    }
    if source_ids:
        attrs["data-source-id"] = source_ids[0]
    if event.source_start_utf16 is not None:
        attrs["data-source-start-utf16"] = event.source_start_utf16
    if event.source_end_utf16 is not None:
        attrs["data-source-end-utf16"] = event.source_end_utf16
    if content_bounds is not None:
        attrs["data-content-start"] = content_bounds[0]
        attrs["data-content-end"] = content_bounds[1]
    if pitched:
        attrs["data-note-index"] = note_index
        attrs["data-part-index"] = part_index
        if playback_tick is not None:
            attrs["data-playback-tick"] = playback_tick
        if note_group is not None:
            attrs["data-note-group"] = note_group
    marks = list(
        dict.fromkeys([*event.articulations, *event.ornaments, *event.technical])
    )
    if marks:
        attrs["data-mark"] = " ".join(marks)
    if event.slide_direction:
        attrs["data-slide-direction"] = event.slide_direction
    for role, role_ids in sorted(event.source_roles.items()):
        if role_ids:
            attrs[f"data-source-role-{role}"] = " ".join(role_ids)
    group = SceneNode(
        "g",
        attrs,
        ink_boxes=tuple(
            BBox(
                x + part.ink_box.left,
                y + part.ink_box.top,
                part.ink_box.width,
                part.ink_box.height,
            )
            for part in event_layout.parts
        ),
    )
    if event.kind == "rest" or not event.pitches:
        group.children.append(
            _text(
                "note",
                x,
                y,
                "0",
                style.note_size,
                anchor="middle",
                scale_x=style.note_width_scale,
                font=style.note_font_face,
                weight=style.note_font_weight,
                attrs=_semantic_attrs(
                    "note", event.source_roles.get("note", source_ids)
                ),
            )
        )
    else:
        rows = pitch_layouts(event, style) if pitch_rows is None else pitch_rows
        for pitch_index, row in enumerate(rows):
            _draw_pitch(group, style, event, row, pitch_index, x, y + row.y)
    _draw_grace_notes(group, event, x, y, style)
    _draw_duration(group, event, x, y, style, right_limit=right_limit)
    if event.dynamic and (
        dynamic := dynamic_layout(event, style, pitch_rows=pitch_rows)
    ):
        group.children.append(
            _text(
                "dynamic",
                x + dynamic.x_offset,
                y + dynamic.baseline,
                event.dynamic,
                dynamic.size,
                anchor="middle",
                scale_x=dynamic.scale_x,
                font=dynamic.font,
                glyph_text=dynamic.glyph,
                attrs=_semantic_attrs("dynamic", event.source_roles.get("dynamic", [])),
            )
        )
    _draw_marks(
        group,
        event,
        x,
        y,
        style,
        instrument_profile=instrument_profile,
        pitch_rows=pitch_rows,
    )
    scene.add(group)
    scene.register_sources(source_ids, bbox)
    notation_boxes = tuple(
        box
        for part, box in zip(event_layout.parts, group.ink_boxes, strict=True)
        if part.role not in {"dynamic", "lyric"}
    )
    attachment_top = (
        slur_attachment_top(event, style, pitch_rows=pitch_rows)
        if event.tie_start or event.tie_stop or event.slur_start or event.slur_stop
        else None
    )
    return _Anchor(
        x,
        y,
        bbox,
        event,
        notation_boxes=notation_boxes,
        attachment_top=attachment_top,
        pitch_rows=pitch_rows,
    ), pitched


def _draw_extension_event(
    scene: PublicationScene,
    event: Event,
    style: PublicationStyle,
    x: float,
    y: float,
    *,
    right_limit: float | None = None,
    content_bounds: tuple[float, float] | None = None,
) -> tuple[_Anchor, bool]:
    """Draw one beat-slot extension dash centered on its beat anchor."""

    left = x - style.extension_line_length / 2
    right = x + style.extension_line_length / 2
    if right_limit is not None:
        right = min(right, right_limit)
    cy = y + duration_extension_y(style)
    top = cy - style.stroke_width / 2
    bottom = cy + style.stroke_width / 2
    bbox = BBox(left, top, max(0.0, right - left), bottom - top)
    attrs: dict[str, str | float | int] = {
        "class": "source-anchor",
        "data-note-token": event.source_token or "-",
        "data-bbox": bbox.as_data(),
    }
    if content_bounds is not None:
        attrs["data-content-start"] = content_bounds[0]
        attrs["data-content-end"] = content_bounds[1]
    group = SceneNode("g", attrs)
    if right > left:
        group.children.append(
            _line("extension-line", left, cy, right, cy, style.stroke_width)
        )
    scene.add(group)
    return _Anchor(x, y, bbox, event), False


def _draw_pitch(
    group: SceneNode,
    style: PublicationStyle,
    event: Event,
    row: PitchLayout,
    pitch_index: int,
    x: float,
    y: float,
) -> None:
    pitch = row.pitch
    role_note_ids = event.source_roles.get("note", [])
    # Text round-trips retain the ordered note-role provenance but not the
    # per-pitch fields. Recover the exact chord-tone mapping when it is complete.
    if pitch.source_id:
        note_ids = [pitch.source_id]
    elif len(role_note_ids) == len(event.pitches):
        note_ids = [role_note_ids[pitch_index]]
    else:
        note_ids = role_note_ids
    accidental_ids = event.source_roles.get("accidental", [])
    exact_accidental_ids = (
        [pitch.accidental_source_id]
        if pitch.accidental_source_id
        else (
            [accidental_ids[pitch_index]]
            if pitch_index < len(accidental_ids)
            else accidental_ids
        )
    )
    glyph_scale_x = style.chord_scale_x if row.chorded else 1.0
    glyph_scale_y = style.chord_scale_y if row.chorded else 1.0
    note_scale_x = glyph_scale_x * style.note_width_scale
    if row.accidental_box is not None:
        accidental = _accidental_text(pitch)
        glyph_box, size, face = _accidental_glyph(
            accidental, style, chorded=row.chorded
        )
        group.children.append(
            _text(
                "accidental",
                x + row.accidental_box.left - glyph_box.left,
                y - row.y + row.accidental_box.top - glyph_box.top,
                accidental,
                size,
                anchor="middle",
                scale_x=glyph_scale_x * style.accidental_width_scale,
                scale_y=glyph_scale_y,
                font=face,
                attrs=_semantic_attrs("accidental", exact_accidental_ids),
            )
        )
    group.children.append(
        _text(
            "note",
            x,
            y,
            str(max(0, min(7, pitch.degree))),
            style.note_size,
            anchor="middle",
            scale_x=note_scale_x,
            scale_y=glyph_scale_y,
            font=style.note_font_face,
            weight=style.note_font_weight,
            attrs=_semantic_attrs("note", note_ids),
        )
    )
    if pitch.octave:
        for box in row.octave_boxes:
            group.children.append(
                _circle(
                    "octave-dot",
                    x,
                    y + (box.top + box.bottom) / 2 - row.y,
                    (box.right - box.left) / 2,
                    fill=True,
                    attrs=_semantic_attrs("octave-dot", note_ids),
                )
            )


def _draw_duration(
    group: SceneNode,
    event: Event,
    x: float,
    y: float,
    style: PublicationStyle,
    *,
    right_limit: float | None = None,
) -> None:
    extensions = _duration_extension_count(event)
    extension_y = y + duration_extension_y(style)
    if extensions:
        extension_start = _duration_extension_start(event, style)
        for index in range(extensions):
            ex1 = x + extension_start + index * style.extension_line_step
            ex2 = ex1 + style.extension_line_length
            if right_limit is not None:
                ex2 = min(ex2, right_limit)
            if ex2 <= ex1:
                continue
            group.children.append(
                _line(
                    "extension-line",
                    ex1,
                    extension_y,
                    ex2,
                    extension_y,
                    style.stroke_width,
                )
            )
    for box in duration_dot_boxes(event, style):
        dot_x = x + (box.left + box.right) / 2
        radius = box.width / 2
        if right_limit is not None and dot_x + radius > right_limit:
            continue
        group.children.append(
            _circle(
                "rhythm-dot",
                dot_x,
                y + (box.top + box.bottom) / 2,
                radius,
                fill=True,
            )
        )


def _draw_grace_notes(
    group: SceneNode,
    event: Event,
    x: float,
    y: float,
    style: PublicationStyle,
) -> None:
    for position in ("before", "after"):
        layout = grace_layout(event, style, position)
        if layout is None:
            continue
        grace_group = SceneNode(
            "g",
            {
                "class": "grace-notes",
                "data-grace-position": position,
                "data-grace-count": len(layout.notes),
                "data-bbox": BBox(
                    x + layout.ink_box.left,
                    y + layout.ink_box.top,
                    layout.ink_box.width,
                    layout.ink_box.height,
                ).as_data(),
            },
        )
        for note in layout.notes:
            _draw_pitch(
                grace_group,
                layout.style,
                note.event,
                note.row,
                0,
                x + layout.offset_x + note.x,
                y + layout.baseline,
            )
        start, first_control, second_control, end = layout.connector_points
        grace_group.children.append(
            SceneNode(
                "path",
                {
                    "class": "grace-connector",
                    "d": (
                        f"M {x + start[0]:g} {y + start[1]:g} "
                        f"C {x + first_control[0]:g} {y + first_control[1]:g} "
                        f"{x + second_control[0]:g} {y + second_control[1]:g} "
                        f"{x + end[0]:g} {y + end[1]:g}"
                    ),
                    "stroke": "#171717",
                    "stroke-width": layout.connector_stroke_width,
                    "fill": "none",
                    "stroke-linecap": "round",
                },
            )
        )
        beam = layout.rhythm_box
        beam_y = y + (beam.top + beam.bottom) / 2
        line = _line(
            "duration-line grace-rhythm-line",
            x + beam.left,
            beam_y,
            x + beam.right,
            beam_y,
            beam.height,
        )
        line.attrs["stroke-linecap"] = "butt"
        grace_group.children.append(line)
        group.children.append(grace_group)


def _draw_marks(
    group: SceneNode,
    event: Event,
    x: float,
    y: float,
    style: PublicationStyle,
    *,
    instrument_profile: InstrumentProfile = "general",
    pitch_rows: tuple[PitchLayout, ...] | None = None,
) -> None:
    layouts = mark_layouts(event, style, pitch_rows=pitch_rows)
    layouts_by_mark: dict[str, list[MarkLayout]] = {}
    for layout in layouts:
        layouts_by_mark.setdefault(layout.mark_id, []).append(layout)
    role_offsets = {"articulation": 0, "ornament": 0, "technical": 0}
    for mark_id, mark_group in layouts_by_mark.items():
        if mark_id in event.articulations or mark_id == event.articulation:
            role = "articulation"
        elif mark_id in event.ornaments:
            role = "ornament"
        else:
            role = "technical"
        role_ids = event.source_roles.get(role, [])
        role_index = role_offsets[role]
        exact_ids = [role_ids[role_index]] if role_index < len(role_ids) else role_ids
        role_offsets[role] += 1
        attrs = _semantic_attrs(role, exact_ids)
        for layout in mark_group:
            group.children.append(
                build_mark_graphic(
                    mark_id,
                    x + layout.x,
                    y + layout.y,
                    style,
                    role=role,
                    source_attrs=attrs,
                    content_height=layout.content_height,
                    instrument_profile=instrument_profile,
                )
            )


def _draw_rhythm_lines(
    scene: PublicationScene,
    anchors: list[_Anchor],
    left_limit: float | None = None,
    right_limit: float | None = None,
    style: PublicationStyle | None = None,
    beat_boundaries: list[Fraction] | None = None,
) -> None:
    baseline_anchors = [
        anchor
        for anchor in anchors
        if (
            (_rhythm_line_count(anchor.event) > 0 and not anchor.event.beams)
            or any(beam.number.isdigit() for beam in anchor.event.beams)
        )
    ]
    shared_baseline = (
        max(
            (_rhythm_line_base(anchor, style) for anchor in baseline_anchors),
            default=0.0,
        )
        if style is not None
        else None
    )
    maximum_level = max(
        (
            max(
                _rhythm_line_count(anchor.event),
                max(
                    (
                        int(beam.number)
                        for beam in anchor.event.beams
                        if beam.number.isdigit()
                    ),
                    default=0,
                ),
            )
            for anchor in anchors
        ),
        default=0,
    )
    for level in range(1, maximum_level + 1):
        run: list[_Anchor] = []
        for anchor in [*anchors, None]:
            eligible = (
                anchor is not None
                and _rhythm_line_count(anchor.event) >= level
                and not anchor.event.beams
            )
            if eligible and (
                not run or _rhythm_events_connect(run[-1].event, anchor.event)
            ):
                run.append(anchor)
                continue
            if run:
                _draw_rhythm_run(
                    scene,
                    run,
                    level,
                    left_limit=left_limit,
                    right_limit=right_limit,
                    style=style,
                    baseline=shared_baseline,
                    beat_boundaries=beat_boundaries,
                )
                run = []
            if eligible and anchor is not None:
                run = [anchor]
        _draw_explicit_beam_level(
            scene,
            anchors,
            level,
            left_limit=left_limit,
            right_limit=right_limit,
            style=style,
            baseline=shared_baseline,
            beat_boundaries=beat_boundaries,
        )


def _event_pitch_override(
    overrides: _PitchOverrides | None, event: Event
) -> tuple[PitchLayout, ...] | None:
    if not overrides or not any(pitch.octave < 0 for pitch in event.pitches):
        return None
    return overrides.get((lane_key(event), event.start or Fraction(0)))


def _measure_low_octave_positions(
    cell: _Cell,
    part_index: int,
    width: float,
    style: PublicationStyle,
    keys: list[LaneKey],
) -> _PitchOverrides:
    if (
        part_index >= len(cell.measures)
        or (measure := cell.measures[part_index]) is None
    ):
        return {}
    if not any(pitch.octave < 0 for event in measure.events for pitch in event.pitches):
        return {}
    if not any(event.beams or _rhythm_line_count(event) for event in measure.events):
        return {}
    events = sorted(
        _visual_events(measure), key=lambda event: event.start or Fraction(0)
    )
    lanes = (
        [[event for event in events if lane_key(event) == key] for key in keys]
        if keys
        else [events]
    )
    gutter = style.barline_gutter
    profile = cell.spacing or _spacing_profile(cell.measures, style)
    positions = profile.positions(
        gutter + cell.edge_left, width - gutter - cell.edge_right
    )
    repeat_gutter = min(12.0, max(10.0, gutter - 3.0)) + 3.0
    left = max(gutter, repeat_gutter if measure.repeat_start else 0.0)
    right = width - max(gutter, repeat_gutter if measure.repeat_end else 0.0)
    boundaries = _beat_boundaries(measure) if style.break_beams_at_beat else None
    overrides: _PitchOverrides = {}
    for lane in lanes:
        anchors = [
            _Anchor(positions[event.start or Fraction(0)], 0.0, BBox(0, 0, 0, 0), event)
            for event in lane
        ]
        # Reuse the drawn spans so explicit hooks, clipping and tuplets take
        # exactly the same path when measuring the space for low octave dots.
        probe = PublicationScene(width, 0.0, 0)
        _draw_rhythm_lines(probe, anchors, left, right, style, boundaries)
        segments = [
            (
                float(line.attrs["x1"]),
                float(line.attrs["x2"]),
                float(line.attrs["y1"]) + float(line.attrs["stroke-width"]) / 2,
            )
            for line in probe.nodes
        ]
        if not segments:
            continue
        for anchor in anchors:
            event = anchor.event
            if not any(pitch.octave < 0 for pitch in event.pitches):
                continue
            original = pitch_layouts(event, style)
            rows = list(original)
            lowest = rows[-1]
            if lowest.pitch.octave >= 0:
                continue
            first = lowest.octave_boxes[0]
            beam_bottom = max(
                (
                    bottom
                    for start, stop, bottom in segments
                    if start < anchor.x + first.right and anchor.x + first.left < stop
                ),
                default=-math.inf,
            )
            clearance = (
                style.chord_attachment_clearance
                if len(rows) > 1
                else style.event_clearance
            )
            shift = max(0.0, beam_bottom + clearance - first.top)
            if shift > 0:
                rows[-1] = replace(
                    lowest,
                    octave_boxes=tuple(
                        InkBox(box.left, box.top + shift, box.right, box.bottom + shift)
                        for box in lowest.octave_boxes
                    ),
                )
            if tuple(rows) != original:
                overrides[(lane_key(event), event.start or Fraction(0))] = tuple(rows)
    return overrides


def _split_anchors_by_beat(
    anchors: list[_Anchor], beat_boundaries: list[Fraction]
) -> list[list[_Anchor]]:
    interiors = [boundary for boundary in beat_boundaries if boundary > 0]
    groups: list[list[_Anchor]] = [[anchors[0]]] if anchors else []
    for previous, current in zip(anchors, anchors[1:]):
        prev_start = previous.event.start
        curr_start = current.event.start
        crossed = (
            prev_start is not None
            and curr_start is not None
            and any(prev_start < boundary <= curr_start for boundary in interiors)
        )
        if crossed and not (
            _event_tuplet_spans(previous.event)
            and _rhythm_events_connect(previous.event, current.event)
        ):
            groups.append([current])
        else:
            groups[-1].append(current)
    return groups


def _draw_rhythm_segment(
    scene: PublicationScene,
    anchors: list[_Anchor],
    line_baseline: float,
    *,
    left_limit: float | None = None,
    right_limit: float | None = None,
    style: PublicationStyle | None = None,
    side_extent: float | None = None,
) -> None:
    source_ids = list(
        dict.fromkeys(
            source_id
            for anchor in anchors
            for source_id in (
                anchor.event.source_roles.get("note", []) or anchor.event.source_ids
            )
        )
    )
    if side_extent is None:
        side_extent = style.rhythm_line_side_extent if style else 12.0
    x1 = anchors[0].x - side_extent
    x2 = anchors[-1].x + side_extent
    if left_limit is not None:
        x1 = max(x1, left_limit)
    if right_limit is not None:
        x2 = min(x2, right_limit)
    if x2 <= x1:
        return
    stroke_width = style.rhythm_line_stroke_width if style else _SPANNER_STROKE
    source_ids_tuple = tuple(source_ids)
    layout = SpanLayout(
        "rhythm",
        BBox(
            x1,
            line_baseline - stroke_width / 2,
            x2 - x1,
            stroke_width,
        ),
        source_ids_tuple,
    )
    node = _line(
        "duration-line beam-line",
        x1,
        line_baseline,
        x2,
        line_baseline,
        stroke_width,
    )
    node.attrs.update(_span_attrs(layout))
    scene.add(node)
    scene.register_sources(list(layout.source_ids), layout.bbox)


def _draw_rhythm_run(
    scene: PublicationScene,
    anchors: list[_Anchor],
    level: int,
    *,
    left_limit: float | None = None,
    right_limit: float | None = None,
    style: PublicationStyle | None = None,
    baseline: float | None = None,
    beat_boundaries: list[Fraction] | None = None,
) -> None:
    line_baseline = (
        baseline
        if baseline is not None
        else max(_rhythm_line_base(anchor, style) for anchor in anchors)
    ) + (level - 1) * (style.rhythm_line_level_step if style else 6.0)
    if style is not None and style.break_beams_at_beat and beat_boundaries:
        groups = _split_anchors_by_beat(anchors, beat_boundaries)
        segment_extent: float | None = style.rhythm_line_break_segment_extent
    else:
        groups = [anchors]
        segment_extent = None
    for group in groups:
        _draw_rhythm_segment(
            scene,
            group,
            line_baseline,
            left_limit=left_limit,
            right_limit=right_limit,
            style=style,
            side_extent=segment_extent,
        )


def _draw_explicit_beam_level(
    scene: PublicationScene,
    anchors: list[_Anchor],
    level: int,
    *,
    left_limit: float | None = None,
    right_limit: float | None = None,
    style: PublicationStyle | None = None,
    baseline: float | None = None,
    beat_boundaries: list[Fraction] | None = None,
) -> None:
    runs: dict[tuple[str | None, str | None], list[_Anchor]] = {}
    for anchor in anchors:
        key = (anchor.event.staff, anchor.event.voice)
        run = runs.setdefault(key, [])
        status = next(
            (
                beam.status
                for beam in anchor.event.beams
                if beam.number.isdigit() and int(beam.number) == level
            ),
            None,
        )
        if status == "begin":
            if run:
                _draw_rhythm_run(
                    scene,
                    run,
                    level,
                    left_limit=left_limit,
                    right_limit=right_limit,
                    style=style,
                    baseline=baseline,
                    beat_boundaries=beat_boundaries,
                )
            runs[key] = [anchor]
        elif status == "continue" and run:
            run.append(anchor)
        elif status == "end" and run:
            run.append(anchor)
            _draw_rhythm_run(
                scene,
                run,
                level,
                left_limit=left_limit,
                right_limit=right_limit,
                style=style,
                baseline=baseline,
                beat_boundaries=beat_boundaries,
            )
            runs[key] = []
        elif status in {"forward-hook", "backward-hook"}:
            line_baseline = (
                baseline if baseline is not None else _rhythm_line_base(anchor, style)
            ) + (level - 1) * (style.rhythm_line_level_step if style else 6.0)
            if status == "forward-hook":
                hook_length = style.beam_hook_length if style else 18.0
                following = next((item for item in anchors if item.x > anchor.x), None)
                if following is not None:
                    hook_length = min(hook_length, (following.x - anchor.x) * 0.45)
                hook = [
                    _Anchor(anchor.x, anchor.y, anchor.bbox, anchor.event),
                    _Anchor(
                        anchor.x + hook_length,
                        anchor.y,
                        anchor.bbox,
                        anchor.event,
                    ),
                ]
            else:
                hook_length = style.beam_hook_length if style else 18.0
                preceding = next(
                    (item for item in reversed(anchors) if item.x < anchor.x), None
                )
                if preceding is not None:
                    hook_length = min(hook_length, (anchor.x - preceding.x) * 0.45)
                hook = [
                    _Anchor(
                        anchor.x - hook_length,
                        anchor.y,
                        anchor.bbox,
                        anchor.event,
                    ),
                    _Anchor(anchor.x, anchor.y, anchor.bbox, anchor.event),
                ]
            x1 = hook[0].x
            x2 = hook[1].x
            if left_limit is not None:
                x1 = max(x1, left_limit)
            if right_limit is not None:
                x2 = min(x2, right_limit)
            if x2 <= x1:
                continue
            stroke_width = style.rhythm_line_stroke_width if style else _SPANNER_STROKE
            source_ids = tuple(
                anchor.event.source_roles.get("note", []) or anchor.event.source_ids
            )
            layout = SpanLayout(
                "beam-hook",
                BBox(
                    x1,
                    line_baseline - stroke_width / 2,
                    x2 - x1,
                    stroke_width,
                ),
                source_ids,
            )
            node = _line(
                "duration-line beam-line",
                x1,
                line_baseline,
                x2,
                line_baseline,
                stroke_width,
            )
            node.attrs.update(_span_attrs(layout))
            scene.add(node)
            scene.register_sources(list(layout.source_ids), layout.bbox)
        elif run:
            _draw_rhythm_run(
                scene,
                run,
                level,
                left_limit=left_limit,
                right_limit=right_limit,
                style=style,
                baseline=baseline,
                beat_boundaries=beat_boundaries,
            )
            runs[key] = []
    for run in runs.values():
        if run:
            _draw_rhythm_run(
                scene,
                run,
                level,
                left_limit=left_limit,
                right_limit=right_limit,
                style=style,
                baseline=baseline,
                beat_boundaries=beat_boundaries,
            )


def _rhythm_line_base(anchor: _Anchor, style: PublicationStyle | None = None) -> float:
    resolved_style = style or PublicationStyle()
    return anchor.y + _rhythm_line_offset(anchor.event, resolved_style)


def _rhythm_line_offset(event: Event, style: PublicationStyle) -> float:
    rows = pitch_layouts(event, style)
    note_bottom = max((row.note_box.bottom for row in rows), default=0.0)
    return note_bottom + _rhythm_line_gap(event, style)


def _rhythm_events_connect(previous: Event, current: Event) -> bool:
    if previous.voice != current.voice or previous.staff != current.staff:
        return False
    if (
        previous.start is not None
        and current.start is not None
        and previous.start + previous.duration != current.start
    ):
        return False
    previous_spans = {span.id for span in _event_tuplet_spans(previous)}
    current_spans = {span.id for span in _event_tuplet_spans(current)}
    # An inferred beam should not merge ordinary notes on either side of a tuplet.
    return not (previous_spans or current_spans) or bool(previous_spans & current_spans)


def _tie_pitch(pitch: JianpuPitch, key: str) -> tuple[str, Fraction, int]:
    return jianpu_pitch_to_written(pitch.degree, pitch.accidental, pitch.octave, key)


def _tie_shares_pitch(start: _Anchor, stop: _Anchor) -> bool:
    start_pitches = {_tie_pitch(pitch, start.key) for pitch in start.event.pitches}
    return any(
        _tie_pitch(pitch, stop.key) in start_pitches for pitch in stop.event.pitches
    )


def _adjacent_tie(start: _Anchor, stop: _Anchor) -> bool:
    return (
        start.tie_end is not None
        and start.tie_end == stop.onset
        and _tie_shares_pitch(start, stop)
    )


def _route_spanners(
    scene: PublicationScene,
    state: _OpenSpanners,
    anchor: _Anchor,
    left: float,
    right: float,
    style: PublicationStyle,
    *,
    lane: LaneKey = (None, "1"),
) -> None:
    event = anchor.event
    lane_state = state.lane(lane)
    if (lane, "tie") in state.continuations or (lane, "slur") in state.continuations:
        state.row_tops[lane] = min(
            min((box.y for box in anchor.notation_boxes), default=anchor.bbox.y),
            state.row_tops.get(lane, math.inf),
        )
    for kind in ("tie", "slur", "slide", "trill"):
        start = bool(getattr(event, f"{kind}_start"))
        stop = bool(getattr(event, f"{kind}_stop"))
        current = getattr(lane_state, kind)
        source_lane = lane
        if (
            kind == "tie"
            and stop
            and (
                current is None
                or not _tie_shares_pitch(current, anchor)
                or (
                    current.event.voice != event.voice
                    and not _adjacent_tie(current, anchor)
                )
            )
        ):
            # Automatic conversion can collapse a MusicXML voice into the
            # unnumbered melody row on either side of a barline.
            matches = [
                (key, pending.tie)
                for key, pending in state.lanes.items()
                if key != lane
                and pending.tie is not None
                and ((pending.tie.event.voice is None) != (event.voice is None))
                and _adjacent_tie(pending.tie, anchor)
            ]
            if len(matches) == 1:
                source_lane, current = matches[0]
            else:
                if current is not None and current.event.voice == event.voice:
                    lane_state.tie = None
                    state.continuations.discard((lane, "tie"))
                current = None
        if stop and current is not None:
            moved = kind == "tie" and source_lane != lane
            start_anchor = (
                replace(current, y=anchor.y)
                if moved and current.continuation_start
                else current
            )
            node = _spanner(
                kind,
                start_anchor,
                anchor,
                style=style,
                continuation_start=current.continuation_start,
            )
            scene.add(node)
            _register_span_node(scene, node)
            setattr(state.lane(source_lane), kind, None)
            state.continuations.discard((source_lane, kind))
        if start:
            setattr(lane_state, kind, anchor)


def _start_spanner_continuations(
    state: _OpenSpanners,
    left: float,
    baseline: float,
    *,
    lane_offsets: dict[LaneKey, float] | None = None,
) -> None:
    state.row_tops.clear()
    for lane, kind in tuple(state.continuations):
        lane_state = state.lanes.get(lane)
        current = getattr(lane_state, kind) if lane_state is not None else None
        if current is None:
            state.continuations.discard((lane, kind))
            continue
        lane_baseline = baseline + (lane_offsets or {}).get(lane, 0.0)
        setattr(
            lane_state,
            kind,
            _Anchor(
                left + 3.0,
                lane_baseline,
                BBox(left + 3.0, lane_baseline - 20.0, 1.0, 40.0),
                current.event,
                continuation_start=True,
                onset=current.onset,
                tie_end=current.tie_end,
                key=current.key,
            ),
        )


def _finish_spanners(
    scene: PublicationScene,
    state: _OpenSpanners,
    right: float,
    staff_y: float,
    style: PublicationStyle,
    *,
    ending_at: Fraction | None = None,
) -> None:
    for lane, lane_state in state.lanes.items():
        for kind in ("tie", "slur", "slide", "trill"):
            current = getattr(lane_state, kind)
            if current is None:
                continue
            if (
                kind == "tie"
                and ending_at is not None
                and current.tie_end is not None
                and current.tie_end < ending_at
            ):
                lane_state.tie = None
                state.continuations.discard((lane, kind))
                continue
            end = _Anchor(
                right - 3,
                current.y,
                BBox(right - 3, current.y, 1, 1),
                current.event,
                key=current.key,
            )
            node = _spanner(
                kind,
                current,
                end,
                style=style,
                continuation=True,
                continuation_start=current.continuation_start
                and kind in {"tie", "slur"},
                row_top=state.row_tops.get(lane),
            )
            scene.add(node)
            _register_span_node(scene, node)
            state.continuations.add((lane, kind))


def _slide_above_reserve(style: PublicationStyle) -> float:
    return max(18.0, style.note_size * 0.55 + style.spanner_base_clearance)


def _tie_marks_at_endpoint(anchor: _Anchor, style: PublicationStyle) -> list[InkBox]:
    event = anchor.event
    if not (
        event.articulation or event.articulations or event.ornaments or event.technical
    ):
        return []
    return [
        InkBox(
            anchor.x + mark.ink_box.left,
            anchor.y + mark.ink_box.top,
            anchor.x + mark.ink_box.right,
            anchor.y + mark.ink_box.bottom,
        )
        for mark in mark_layouts(event, style, pitch_rows=anchor.pitch_rows)
    ]


def _spanner(
    kind: str,
    start: _Anchor,
    end: _Anchor,
    style: PublicationStyle | None = None,
    continuation: bool = False,
    continuation_start: bool = False,
    chord_tone: tuple[int, int] | None = None,
    *,
    row_top: float | None = None,
) -> SceneNode:
    resolved_style = style or PublicationStyle()
    if (
        kind == "tie"
        and chord_tone is None
        and (start.event.is_chord or end.event.is_chord)
    ):
        first_rows = start.pitch_rows or pitch_layouts(start.event, resolved_style)
        last_rows = end.pitch_rows or pitch_layouts(end.event, resolved_style)
        children = [
            _spanner(
                kind,
                start,
                end,
                resolved_style,
                continuation,
                continuation_start,
                (first_index, last_index),
                row_top=row_top,
            )
            for first_index, first in enumerate(first_rows)
            for last_index, last in enumerate(last_rows)
            if _tie_pitch(first.pitch, start.key) == _tie_pitch(last.pitch, end.key)
        ]
        if children:
            boxes = [
                list(map(float, str(child.attrs["data-bbox"]).split()))
                for child in children
            ]
            x = min(box[0] for box in boxes)
            y = min(box[1] for box in boxes)
            right = max(box[0] + box[2] for box in boxes)
            bottom = max(box[1] + box[3] for box in boxes)
            source_ids = tuple(
                dict.fromkeys(
                    source_id
                    for child in children
                    for source_id in str(child.attrs.get("data-source-ids", "")).split()
                )
            )
            layout = SpanLayout(
                "tie",
                BBox(x, y, right - x, bottom - y),
                source_ids,
                "end" if continuation else "start" if continuation_start else "none",
            )
            return SceneNode(
                "g",
                {"class": "chord-ties", **_span_attrs(layout, role="tie")},
                children=children,
            )
    ink_width = _SPANNER_STROKE
    arc_bounds = None
    if kind == "trill":
        trill_mark = (
            next(
                (
                    mark
                    for mark in mark_layouts(start.event, resolved_style)
                    if mark.mark_id == "trill-mark"
                ),
                None,
            )
            if not continuation_start
            else None
        )
        if trill_mark is not None:
            sx = start.x + trill_mark.ink_box.right + 2.0
            base = start.y + (trill_mark.ink_box.top + trill_mark.ink_box.bottom) / 2
        else:
            sx = start.x + 4.0
            base = min(start.bbox.y, end.bbox.y) + resolved_style.annotation_size / 2
        ex = max(sx + 6.0, end.x - resolved_style.note_size * 0.35)
        mark_height = (
            trill_mark.ink_box.bottom - trill_mark.ink_box.top
            if trill_mark is not None
            else mark_graphic_box("trill-mark", resolved_style).height
        )
        tail_height = mark_height * 0.43
        d = trill_tail_path(sx, ex, base, tail_height)
        ink_width = 0.0
        trill_points = ((sx, base - tail_height / 2), (ex, base + tail_height / 2))
    elif kind == "slide":
        direction = start.event.slide_direction or "up"
        distance = max(0.0, end.x - start.x)
        inset = min(
            resolved_style.slide_endpoint_offset,
            max(4.0, distance * 0.20),
        )
        sx = start.x + inset
        ex = end.x - inset
        if ex <= sx + 4:
            sx = start.x + 2
            ex = max(sx + 4, end.x - 2)
        span = ex - sx
        base = min(start.bbox.y, end.bbox.y) - resolved_style.spanner_base_clearance
        sy = base + (2.0 if direction == "up" else -1.0)
        ey = base + (-2.0 if direction == "up" else 3.0)
        cx = (sx + ex) / 2
        cy = min(sy, ey) - max(6.0, min(14.0, span * 0.16))
        commands = [f"M {sx:g} {sy:g} Q {cx:g} {cy:g} {ex:g} {ey:g}"]
        slide_points = [(sx, sy), (cx, cy), (ex, ey)]
        if not continuation:
            tangent_x = ex - cx
            tangent_y = ey - cy
            tangent_length = max(0.001, math.hypot(tangent_x, tangent_y))
            ux = tangent_x / tangent_length
            uy = tangent_y / tangent_length
            head = 4.5
            wing = 2.5
            left = (
                ex - ux * head + uy * wing,
                ey - uy * head - ux * wing,
            )
            right = (
                ex - ux * head - uy * wing,
                ey - uy * head + ux * wing,
            )
            commands.append(
                f"M {left[0]:g} {left[1]:g} L {ex:g} {ey:g} L {right[0]:g} {right[1]:g}"
            )
            slide_points.extend((left, right))
        d = " ".join(commands)
    else:

        def endpoint_y(anchor: _Anchor, index: int | None) -> float:
            if index is None and kind == "tie":
                top = note_attachment_top(
                    anchor.event, resolved_style, pitch_rows=anchor.pitch_rows
                )
            elif index is None:
                top = (
                    anchor.attachment_top
                    if anchor.attachment_top is not None
                    else slur_attachment_top(
                        anchor.event, resolved_style, pitch_rows=anchor.pitch_rows
                    )
                )
            else:
                rows = anchor.pitch_rows or pitch_layouts(anchor.event, resolved_style)
                row = rows[index]
                top = min(
                    row.note_box.top,
                    min(
                        (dot.top for dot in row.octave_boxes), default=row.note_box.top
                    ),
                )
                if row.accidental_box is not None:
                    top = min(top, row.accidental_box.top)
            return anchor.y + top - resolved_style.note_size * 0.1

        if continuation and continuation_start:
            start_y = (
                row_top - resolved_style.note_size * 0.1
                if row_top is not None
                else endpoint_y(start, None)
            )
            end_y = start_y
        else:
            start_y = (
                0.0
                if continuation_start
                else endpoint_y(start, chord_tone[0] if chord_tone else None)
            )
            end_y = (
                0.0
                if continuation
                else endpoint_y(end, chord_tone[1] if chord_tone else None)
            )
        start_inset = (
            0.0
            if continuation_start
            else arc_endpoint_inset(start.event, resolved_style)
        )
        end_inset = (
            0.0 if continuation else arc_endpoint_inset(end.event, resolved_style)
        )
        if kind == "tie":
            highest_endpoint = (
                start_y
                if continuation
                else end_y
                if continuation_start
                else min(start_y, end_y)
            )
            band_top = highest_endpoint - resolved_style.note_size * TIE_BOW_RISE_RATIO
            gap = resolved_style.note_size * 0.035
            start_marks = (
                []
                if continuation_start
                else _tie_marks_at_endpoint(start, resolved_style)
            )
            end_marks = (
                [] if continuation else _tie_marks_at_endpoint(end, resolved_style)
            )
            left = start.x + start_inset
            right = end.x - end_inset
            safe_left = max(
                (
                    box.right + gap
                    for box in start_marks
                    if box.top <= start_y + gap and box.bottom >= band_top - gap
                ),
                default=left,
            )
            safe_right = min(
                (
                    box.left - gap
                    for box in end_marks
                    if box.top <= end_y + gap and box.bottom >= band_top - gap
                ),
                default=right,
            )
            safe_left, safe_right = max(left, safe_left), min(right, safe_right)
            minimum_span = min(right - left, resolved_style.note_size * 0.40)
            if safe_right - safe_left >= minimum_span:
                start_inset, end_inset = safe_left - start.x, end.x - safe_right
            else:
                # If the remaining opening is too narrow, pass above the stack
                # of marks instead of shrinking the tie to a tiny fragment.
                clear_y = min(
                    (
                        box.top - gap
                        for boxes, endpoint in (
                            (start_marks, start_y),
                            (end_marks, end_y),
                        )
                        for box in boxes
                        if box.top <= endpoint + gap
                        and box.left < right
                        and box.right > left
                    ),
                    default=highest_endpoint,
                )
                start_y = min(start_y, clear_y)
                end_y = min(end_y, clear_y)
        d, arc_bounds = note_arc(
            start.x + start_inset,
            start_y,
            end.x - end_inset,
            end_y,
            resolved_style.note_size,
            from_previous_row=continuation_start,
            to_next_row=continuation,
            bow=kind == "tie",
        )
    source_ids = list(
        dict.fromkeys(
            [
                *start.event.source_roles.get(f"{kind}_start", []),
                *end.event.source_roles.get(f"{kind}_stop", []),
            ]
        )
    )
    if arc_bounds is not None:
        layout = SpanLayout(
            kind,
            arc_bounds,
            tuple(source_ids),
            "end" if continuation else "start" if continuation_start else "none",
        )
    else:
        layout = _spanner_layout(
            kind,
            start,
            end,
            continuation=continuation,
            continuation_start=continuation_start,
            ink_width=ink_width,
            path_points=trill_points if kind == "trill" else tuple(slide_points),
            source_ids=tuple(source_ids),
        )
    attrs: dict[str, str | float | int] = {
        "class": "trill-wavy" if kind == "trill" else kind,
        "d": d,
        **_span_attrs(layout, role=kind),
    }
    if kind == "slide":
        attrs["stroke-width"] = ink_width
    if continuation:
        attrs["data-continuation"] = "end"
    elif continuation_start:
        attrs["data-continuation"] = "start"
    return SceneNode("path", attrs)


def _spanner_layout(
    kind: str,
    start: _Anchor,
    end: _Anchor,
    *,
    continuation: bool,
    continuation_start: bool,
    ink_width: float,
    path_points: tuple[tuple[float, float], ...],
    source_ids: tuple[str, ...],
) -> SpanLayout:
    stroke = ink_width
    xs = [point[0] for point in path_points]
    ys = [point[1] for point in path_points]
    return SpanLayout(
        kind,
        BBox(
            min(xs) - stroke / 2,
            min(ys) - stroke / 2,
            max(xs) - min(xs) + stroke,
            max(ys) - min(ys) + stroke,
        ),
        source_ids,
        "end" if continuation else "start" if continuation_start else "none",
    )


def _span_attrs(
    layout: SpanLayout, *, role: str = "note"
) -> dict[str, str | float | int]:
    attrs: dict[str, str | float | int] = {
        "data-bbox": layout.bbox.as_data(),
        "data-span-kind": layout.kind,
        "data-geometry-owner": f"span:{layout.kind}",
        **_semantic_attrs(role, list(layout.source_ids)),
    }
    if layout.continuation != "none":
        attrs["data-continuation"] = layout.continuation
    return attrs


def _register_span_node(scene: PublicationScene, node: SceneNode) -> None:
    raw_bbox = node.attrs.get("data-bbox")
    raw_ids = node.attrs.get("data-source-ids")
    if not raw_bbox or not raw_ids:
        return
    values = [float(value) for value in str(raw_bbox).split()]
    if len(values) != 4:
        return
    scene.register_sources(
        str(raw_ids).split(), BBox(values[0], values[1], values[2], values[3])
    )


def _draw_system_tuplets(
    scene: PublicationScene,
    lanes: dict[tuple[int, LaneKey | None], list[list[_Anchor]]],
    style: PublicationStyle,
    system_node_start: int,
) -> None:
    slurs = [
        BBox(*(float(value) for value in bbox.split()))
        for node in scene.nodes[system_node_start:]
        if node.attrs.get("data-span-kind") == "slur"
        and isinstance(bbox := node.attrs.get("data-bbox"), str)
    ]
    upper_ink: list[BBox] = []
    for segments in sorted(lanes.values(), key=lambda segments: segments[0][0].y):
        groups: list[_TupletGroup] = []
        offset = 0
        # Keep each measure's split brackets and start/end markers.
        for anchors in segments:
            spans: dict[str, list[int]] = {}
            for index, anchor in enumerate(anchors):
                for span in _event_tuplet_spans(anchor.event):
                    spans.setdefault(span.id, []).append(index)
            for span_id, indices in spans.items():
                notes = [anchors[index] for index in indices]
                count = notes[0].event.tuplet_count or len(notes)
                center = (notes[0].x + notes[-1].x) / 2
                half_width = max(
                    (notes[-1].x - notes[0].x) / 2 + style.tuplet_arc_extend,
                    _tuplet_number_gap_half(count, style) + style.tuplet_arc_height,
                )
                groups.append(
                    _TupletGroup(
                        span_id,
                        notes,
                        offset + indices[0],
                        offset + indices[-1],
                        center - half_width,
                        center + half_width,
                        min(
                            (
                                box.y
                                for anchor in notes
                                for box in anchor.notation_boxes
                            ),
                            default=min(anchor.bbox.y for anchor in notes),
                        ),
                        count,
                    )
                )
            offset += len(anchors)
        layers: dict[int, list[_TupletGroup]] = {}
        assigned: list[_TupletGroup] = []
        # Inner spans are normally shorter. Coincident spans arrive outer first.
        order = sorted(
            enumerate(groups), key=lambda item: (item[1].stop - item[1].start, -item[0])
        )
        for _, group in order:
            group.layer = 1 + max(
                (
                    other.layer
                    for other in assigned
                    if group.left < other.right and other.left < group.right
                ),
                default=-1,
            )
            layers.setdefault(group.layer, []).append(group)
            assigned.append(group)
        placed: list[_TupletGroup] = []
        for layer in sorted(layers):
            peers = sorted(layers[layer], key=lambda group: group.start)
            _position_tuplet_layer(peers, placed, upper_ink, slurs, style)
            placed.extend(peers)
        _draw_tuplets(scene, groups, style)
        upper_ink.extend(
            box
            for anchors in segments
            for anchor in anchors
            for box in anchor.notation_boxes
        )


def _tuplet_number_ink(count: int, style: PublicationStyle) -> InkBox:
    left, top, right, bottom = font_registry().ink_bounds(
        str(count), style.annotation_size
    )
    return _sheared_text_ink(InkBox(left, top, right, bottom), _TUPLET_NUMBER_SHEAR)


def _tuplet_number_gap_half(count: int, style: PublicationStyle) -> float:
    return _tuplet_number_ink(count, style).width / 2 + style.tuplet_number_gap


def _tuplet_rise(count: int, style: PublicationStyle) -> float:
    _, top, _, bottom = font_registry().ink_bounds(str(count), style.annotation_size)
    return style.tuplet_arc_height + max(_TUPLET_STROKE / 2, (bottom - top) / 2)


def _tuplet_reserve(event: Event, style: PublicationStyle) -> float:
    spans = len(_event_tuplet_spans(event))
    if not spans:
        return 0.0
    return (
        style.tuplet_bracket_offset
        + _tuplet_rise(event.tuplet_count or 3, style)
        + (spans - 1) * _tuplet_layer_gap(event.tuplet_count or 3, style)
    )


def _tuplet_layer_gap(count: int, style: PublicationStyle) -> float:
    return max(
        style.tuplet_stack_gap,
        _tuplet_rise(count, style)
        + max(2.0, style.event_clearance / 2)
        + _TUPLET_STROKE / 2,
    )


def _position_tuplet_layer(
    groups: list[_TupletGroup],
    inner: list[_TupletGroup],
    upper_ink: list[BBox],
    slurs: list[BBox],
    style: PublicationStyle,
) -> None:
    gap = max(2.0, style.event_clearance / 2)
    half_stroke = _TUPLET_STROKE / 2
    run: list[_TupletGroup] = []
    low, high, preferred = -math.inf, math.inf, math.inf

    def flush() -> None:
        y = max(low, min(high, preferred))
        for member in run:
            member.y = y
        run.clear()

    for group in groups:
        rise = _tuplet_rise(group.count, style)
        ceiling = group.top - gap - half_stroke
        for child in inner:
            if group.left < child.right and child.left < group.right:
                ceiling = min(
                    ceiling,
                    child.y - _tuplet_layer_gap(child.count, style),
                )
        blockers = [
            box
            for box in upper_ink
            if box.x < group.right + half_stroke
            and group.left - half_stroke < box.x + box.width
        ]
        floor = max(
            (box.y + box.height + rise + gap for box in blockers), default=-math.inf
        )
        target = max(floor, min(ceiling, group.top - style.tuplet_bracket_offset))
        crossing_slurs = [
            box
            for box in slurs
            if box.x < group.right and group.left < box.x + box.width
        ]
        # Keep the shared level outside actual slur ink in the same passage.
        for box in crossing_slurs:
            above = box.y - gap - half_stroke
            below = box.y + box.height + rise + gap
            if target <= above or (
                target < below and (above >= floor or below > ceiling)
            ):
                ceiling = min(ceiling, above)
            else:
                floor = max(floor, below)
            target = max(floor, min(ceiling, target))
        if floor > ceiling:
            # A crowded imported layout can leave no corridor between voices.
            # Clear only the ink this bracket actually encounters.
            for box in sorted(
                blockers + crossing_slurs,
                key=lambda box: box.y + box.height,
                reverse=True,
            ):
                if (
                    ceiling + gap + half_stroke > box.y
                    and ceiling - rise - gap < box.y + box.height
                ):
                    ceiling = box.y - gap - half_stroke
            floor = ceiling
        target = max(floor, min(ceiling, group.top - style.tuplet_bracket_offset))
        floor = max(floor, target - style.tuplet_stack_gap / 2)
        if run and (
            run[-1].stop + 1 != group.start
            or run[-1].count != group.count
            or max(low, floor) > min(high, ceiling)
        ):
            flush()
            low, high, preferred = -math.inf, math.inf, math.inf
        run.append(group)
        low, high, preferred = (
            max(low, floor),
            min(high, ceiling),
            min(preferred, target),
        )
    flush()


def _draw_tuplets(
    scene: PublicationScene, groups: list[_TupletGroup], style: PublicationStyle
) -> None:
    for placement in groups:
        group = placement.anchors
        first, last = group[0], group[-1]
        count, y = placement.count, placement.y
        center = (placement.left + placement.right) / 2
        number_ink = _tuplet_number_ink(count, style)
        gap_half = number_ink.width / 2 + style.tuplet_number_gap
        source_ids = tuple(
            dict.fromkeys(
                source_id
                for item in group
                for source_id in item.event.source_roles.get("tuplet", [])
            )
        )
        arc_stroke = _TUPLET_STROKE
        sx, ex = placement.left, placement.right
        rise = style.tuplet_arc_height
        line_y = y - rise
        span = ex - sx
        left_x, right_x = center - gap_half, center + gap_half
        # Reserve flat shoulders between the curved ends and the group number.
        bend = min(rise * 1.55, (left_x - sx) * 0.72)
        left_bend, right_bend = sx + bend, ex - bend
        control_y = y - rise * 0.55
        left_control = left_bend - bend * 0.55
        right_control = right_bend + bend * 0.55
        first_span = _tuplet_span_for_event(first.event, placement.id)
        last_span = _tuplet_span_for_event(last.event, placement.id)
        first_started = bool(first_span and first_span.start)
        last_stopped = bool(last_span and last_span.stop)
        continuation = (
            "start"
            if first_started and not last_stopped
            else "end"
            if last_stopped and not first_started
            else "none"
        )
        layout = SpanLayout(
            "tuplet",
            BBox(
                sx - arc_stroke / 2,
                y - _tuplet_rise(count, style),
                span + arc_stroke,
                _tuplet_rise(count, style) + arc_stroke / 2,
            ),
            source_ids,
            continuation,
        )
        scene.add(
            SceneNode(
                "path",
                {
                    "class": "tuplet-bracket",
                    "stroke-width": arc_stroke,
                    "d": (
                        f"M {sx:g} {y:g} "
                        f"C {sx:g} {control_y:g} {left_control:g} {line_y:g} "
                        f"{left_bend:g} {line_y:g} H {left_x:g} "
                        f"M {right_x:g} {line_y:g} H {right_bend:g} "
                        f"C {right_control:g} {line_y:g} {ex:g} {control_y:g} "
                        f"{ex:g} {y:g}"
                    ),
                    **_span_attrs(layout, role="tuplet"),
                },
            )
        )
        scene.register_sources(list(layout.source_ids), layout.bbox)
        number_baseline = line_y - (number_ink.top + number_ink.bottom) / 2
        scene.add(
            _text(
                "tuplet-number",
                center - (number_ink.left + number_ink.right) / 2,
                number_baseline,
                str(count),
                style.annotation_size,
                shear_x=_TUPLET_NUMBER_SHEAR,
                attrs={
                    **_semantic_attrs("tuplet", list(layout.source_ids)),
                    "data-span-kind": "tuplet-number",
                },
                interaction_bbox=layout.bbox,
            )
        )


def _event_tuplet_spans(event: Event) -> tuple[TupletSpan, ...]:
    if event.tuplet_spans:
        return tuple(event.tuplet_spans)
    if event.tuplet_id:
        return (
            TupletSpan(
                event.tuplet_id,
                start=event.tuplet_start,
                stop=event.tuplet_stop,
            ),
        )
    return ()


def _tuplet_span_for_event(event: Event, span_id: str) -> TupletSpan | None:
    return next(
        (span for span in _event_tuplet_spans(event) if span.id == span_id),
        None,
    )


def _lookup_event_x(
    event_spans: list[tuple[Fraction, Fraction, float]], start: Fraction
) -> float:
    """按事件实际 x 坐标定位：start 被某事件跨度覆盖时返回该事件 x（歌词
    词元默认 1 拍，start 可能落在长音符内部，与 _apply_lyrics 的附着规则
    一致）；落入事件间隙时在相邻事件 start 点间线性插值；越界钳制端点。"""
    for span_start, span_end, span_x in event_spans:
        if span_start <= start < span_end:
            return span_x
    points = [(span_start, span_x) for span_start, _span_end, span_x in event_spans]
    if start <= points[0][0]:
        return points[0][1]
    if start >= points[-1][0]:
        return points[-1][1]
    pairs = zip(points, points[1:], strict=True)
    for (prev_start, prev_x), (next_start, next_x) in pairs:
        if prev_start <= start <= next_start:
            span = next_start - prev_start
            ratio = float((start - prev_start) / span) if span > 0 else 0.0
            return prev_x + (next_x - prev_x) * ratio
    return points[-1][1]


def _measure_text_blocks(measure: Measure) -> list[TextBlock]:
    event_dynamics = {event.dynamic for event in measure.events if event.dynamic}
    blocks = [
        block
        for block in measure.text_blocks
        if block.text
        and block.bbox is None
        and block.role != "measure_number"
        and block.direction_kind != "metronome"
        and not (
            block.direction_kind == "wedge"
            and block.direction_attributes.get("type") in {"stop", "continue"}
        )
        and not (block.role == "expression" and block.text in event_dynamics)
    ]
    lyric_anchors = {
        (block.text, block.lyric_verse or 1, block.start or Fraction(0))
        for block in blocks
        if block.role == "lyric"
    }
    for event in measure.events:
        lyrics = dict(event.lyrics)
        if event.lyric and 1 not in lyrics:
            lyrics[1] = event.lyric
        if event.kind != "note":
            continue
        for verse, text in lyrics.items():
            event_start = event.start or Fraction(0)
            event_end = event_start + event.duration
            already_positioned = any(
                block.role == "lyric"
                and block.text == text
                and (block.lyric_verse or 1) == verse
                and (
                    (block.start or Fraction(0)) == event_start
                    or (
                        block.duration is not None
                        and event_start <= (block.start or Fraction(0)) < event_end
                    )
                )
                for block in blocks
            )
            if already_positioned:
                continue
            anchor = (text, verse, event_start)
            if anchor in lyric_anchors:
                continue
            blocks.append(
                TextBlock(
                    text=text,
                    role="lyric",
                    measure_number=measure.display_number,
                    start=event_start,
                    lyric_verse=verse,
                    duration=None,
                )
            )
            lyric_anchors.add(anchor)
    return blocks


def _measure_text_layout(
    measure: Measure,
    x: float,
    width: float,
    y: float,
    style: PublicationStyle,
    *,
    event_spans: list[tuple[Fraction, Fraction, float]] | None = None,
    shared_positions: dict[Fraction, float] | None = None,
    pitch_overrides: _PitchOverrides | None = None,
) -> list[TextLayout]:
    blocks = _measure_text_blocks(measure)
    if not blocks:
        return []

    event_bottom = max(
        (
            style.event_baseline
            + measure_event_ink(
                replace(event, lyric=None, lyrics={}),
                style,
                pitch_rows=_event_pitch_override(pitch_overrides, event),
            ).bottom
            for event in measure.events
        ),
        default=style.event_baseline,
    )
    inner_left = x + style.barline_gutter
    inner_right = x + width - style.barline_gutter
    time_positions = (
        shared_positions
        if shared_positions is not None
        else (
            {}
            if event_spans
            else _spacing_profile([measure], style).positions(inner_left, inner_right)
        )
    )
    layouts: list[TextLayout] = []
    previous_bottom = event_bottom
    verse_baselines: dict[int, float] = {}
    lyric_lane_bottom = event_bottom
    blocks.sort(
        key=lambda block: (
            0 if block.role == "lyric" else 1,
            (block.lyric_verse or 1) if block.role == "lyric" else 0,
            block.start or Fraction(0),
        )
    )
    for index, block in enumerate(blocks):
        font_size = block.font_size or (
            style.lyric_size if block.role == "lyric" else style.annotation_size
        )
        ink_left, ink_top, ink_right, ink_bottom = font_registry().ink_bounds(
            block.text, font_size, 500
        )
        advance = font_registry().measure(block.text, font_size, 500)
        if block.start is not None and block.start in time_positions:
            center_x = time_positions[block.start]
        elif block.start is not None and event_spans:
            center_x = _lookup_event_x(event_spans, block.start)
        else:
            center_x = x + width / 2
        if block.role == "lyric":
            verse = block.lyric_verse or 1
            if verse not in verse_baselines:
                _left, verse_top, _right, _bottom = font_registry().ink_bounds(
                    block.text, font_size, 500
                )
                if not verse_baselines:
                    lyric_gap = style.text_lyric_clearance
                    absolute_gap = style.lyric_baseline_clearance is not None
                else:
                    absolute_gap = style.lyric_verse_gap is not None
                    lyric_gap = (
                        style.text_lane_gap
                        if style.lyric_verse_gap is None
                        else style.lyric_verse_gap
                    )
                baseline_clearance = (
                    style.text_lane_clearance
                    if style.lyric_baseline_clearance is None
                    else style.lyric_baseline_clearance
                )
                baseline = max(
                    y + style.base_staff_height + baseline_clearance,
                    y
                    + max(
                        lyric_lane_bottom,
                        _measure_lyric_event_bottom(
                            measure, style, pitch_overrides=pitch_overrides
                        ),
                    )
                    + (0.0 if absolute_gap else lyric_gap)
                    - verse_top,
                )
                if absolute_gap:
                    baseline += lyric_gap
                verse_baselines[verse] = baseline
            else:
                baseline = verse_baselines[verse]
        else:
            baseline = max(
                y + style.base_staff_height + style.text_lane_clearance,
                y + previous_bottom + style.text_lane_gap - ink_top,
            )
        if block.role == "lyric":
            next_block = next(
                (
                    candidate
                    for candidate in blocks[index + 1 :]
                    if candidate.role == "lyric"
                    and (candidate.lyric_verse or 1) == (block.lyric_verse or 1)
                ),
                None,
            )
            melisma = bool(
                next_block
                and next_block.start is not None
                and block.duration is not None
                and next_block.start > block.start + block.duration
            )
            lyric_box = lyric_text_box(block.text, font_size, melisma=melisma)
            center_x = max(
                x - lyric_box.left,
                min(x + width - lyric_box.right, center_x),
            )
            bbox = BBox(
                center_x + lyric_box.left,
                baseline + ink_top,
                lyric_box.width,
                ink_bottom - ink_top,
            )
        else:
            bbox = BBox(
                center_x + ink_left - advance / 2,
                baseline + ink_top,
                ink_right - ink_left,
                ink_bottom - ink_top,
            )
        layouts.append(
            TextLayout(
                block.text,
                bbox,
                "lyric" if block.role == "lyric" else "annotation",
                index,
                font_size,
            )
        )
        if block.role != "lyric":
            previous_bottom = max(previous_bottom, bbox.y + bbox.height - y)
        else:
            lyric_lane_bottom = max(lyric_lane_bottom, bbox.y + bbox.height - y)
    return layouts


def _measure_lyric_event_bottom(
    measure: Measure,
    style: PublicationStyle,
    *,
    pitch_overrides: _PitchOverrides | None = None,
) -> float:
    return max(
        (
            style.event_baseline
            + measure_event_ink(
                replace(event, lyric=None, lyrics={}),
                style,
                pitch_rows=_event_pitch_override(pitch_overrides, event),
            ).bottom
            for event in measure.events
            if event.kind == "note" and (event.lyric or event.lyrics)
        ),
        default=style.event_baseline,
    )


def _draw_measure_text(
    scene: PublicationScene,
    measure: Measure,
    x: float,
    y: float,
    width: float,
    style: PublicationStyle,
    *,
    event_spans: list[tuple[Fraction, Fraction, float]] | None = None,
    shared_positions: dict[Fraction, float] | None = None,
    pitch_overrides: _PitchOverrides | None = None,
) -> None:
    for layout in _measure_text_layout(
        measure,
        x,
        width,
        y,
        style,
        event_spans=event_spans,
        shared_positions=shared_positions,
        pitch_overrides=pitch_overrides,
    ):
        ink_left, ink_top, _right, _bottom = font_registry().ink_bounds(
            layout.text,
            layout.font_size,
            500 if layout.role == "lyric" else 400,
        )
        advance = font_registry().measure(
            layout.text, layout.font_size, 500 if layout.role == "lyric" else 400
        )
        if layout.role == "lyric":
            text_x = layout.bbox.x - ink_left
            text_anchor = "start"
        else:
            # 注解/表情保持居中：anchor="middle" 以 advance 居中。
            text_x = layout.bbox.x + advance / 2 - ink_left
            text_anchor = "middle"
        node = _text(
            "lyric" if layout.role == "lyric" else "annotation",
            text_x,
            layout.bbox.y - ink_top,
            layout.text,
            layout.font_size,
            anchor=text_anchor,
        )
        node.attrs["data-bbox"] = layout.bbox.as_data()
        node.attrs["data-content-start"] = (
            x if layout.role == "lyric" else x + style.barline_gutter
        )
        node.attrs["data-content-end"] = (
            x + width if layout.role == "lyric" else x + width - style.barline_gutter
        )
        scene.add(node)


def _append_ranges(target: list[MeasureRange], cells: list[_Cell]) -> None:
    for cell in cells:
        for measure in cell.measures:
            if measure is None:
                continue
            page = measure.source_page_index or 0
            number = _measure_number(measure.display_number)
            end = (
                number + max(measure.repeat_count, measure.multi_rest_count) - 1
                if number is not None
                else None
            )
            existing = next(
                (item for item in target if item.source_page_index == page), None
            )
            if existing is None:
                target.append(
                    MeasureRange(
                        page, number, end if measure.multi_rest_count > 1 else number
                    )
                )
            else:
                if number is not None:
                    existing.start_measure_number = min(
                        existing.start_measure_number or number, number
                    )
                    existing.end_measure_number = max(
                        existing.end_measure_number or number,
                        end or number,
                    )
            break


def _measure_number(value: object) -> int | None:
    text = str(value or "").strip()
    return int(text) if text.isdigit() else None


def _multi_rest_axis(style: PublicationStyle) -> float:
    return style.event_baseline - style.note_size * 0.32


def _part_name(parts: list[list[JianpuScore]], index: int) -> str:
    return next(
        (score.part_name for score in parts[index] if score.part_name),
        f"声部 {index + 1}",
    )


def _normalized_part_name(name: str) -> str:
    """Normalize common multi-staff suffixes before automatic grouping."""
    normalized, _ = split_staff_name(name)
    return re.sub(r"\s+", " ", normalized).strip().casefold()


def _part_groups(parts: list[list[JianpuScore]]) -> list[tuple[int, int]]:
    """Return contiguous groups of staves belonging to the same instrument."""
    count = len(parts)
    if count == 0:
        return []
    groups: list[tuple[int, int]] = []
    start = 0
    previous = _normalized_part_name(_part_name(parts, 0))
    previous_staff = _staff_number(parts[0])
    for index in range(1, count):
        current = _normalized_part_name(_part_name(parts, index))
        staff = _staff_number(parts[index])
        if current != previous or (
            staff == 1
            and previous_staff is not None
            and (previous_staff > 1 or is_grand_staff_name(current))
        ):
            groups.append((start, index))
            start = index
            previous = current
        previous_staff = staff
    groups.append((start, count))
    return groups


def _staff_number(pages: list[JianpuScore]) -> int | None:
    for score in pages:
        staff = score.part_staff or split_staff_name(score.part_name)[1]
        if staff and staff.isdigit():
            return int(staff)
    return None


def _staff_brace_groups(
    parts: list[list[JianpuScore]], groups: list[tuple[int, int]]
) -> set[tuple[int, int]]:
    braces = set()
    for start, end in groups:
        if end - start < 2:
            continue
        source_parts_by_page: dict[int, set[str]] = {}
        for pages in parts[start:end]:
            for score in pages:
                if score.musicxml_part_id:
                    source_parts_by_page.setdefault(score.page_index, set()).add(
                        score.musicxml_part_id
                    )
        if any(len(ids) > 1 for ids in source_parts_by_page.values()):
            continue
        staves = [_staff_number(pages) for pages in parts[start:end]]
        if None not in staves and len(set(staves)) == len(staves):
            braces.add((start, end))
        elif not source_parts_by_page and all(staff is None for staff in staves):
            # Older history stores only the displayed part name.
            if is_grand_staff_name(_part_name(parts, start)):
                braces.add((start, end))
    return braces


def _event_token(event: Event) -> str:
    if event.kind == "rest" or not event.pitches:
        return "0"
    values = [str(pitch.degree) for pitch in event.pitches]
    return values[0] if len(values) == 1 else "[" + "+".join(values) + "]"


def _visual_events(measure: Measure) -> list[Event]:
    events = [
        e
        for e in measure.events
        if not (e.kind == "rest" and e.hidden and e.tuplet_id is None)
    ]
    if len(events) == 1:
        event = events[0]
        if (
            event.generated
            and event.kind == "rest"
            and event.duration >= measure.duration
        ):
            beat = Fraction(4, max(1, measure.beat_type))
            count = max(1, int(measure.duration / beat))
            return [
                replace(
                    event,
                    duration=beat,
                    start=beat * index,
                    source_ids=list(event.source_ids) if index == 0 else [],
                    source_roles=dict(event.source_roles) if index == 0 else {},
                )
                for index in range(count)
            ]
    resolved: list[Event] = []
    cursor = Fraction(0)
    for event in events:
        start = event.start if event.start is not None else cursor
        resolved.append(
            event if event.start is not None else replace(event, start=start)
        )
        cursor = start + event.duration
    return [piece for event in resolved for piece in _split_visual_event(event)]


def _split_visual_event(event: Event) -> list[Event]:
    if event.kind == "rest":
        return _split_long_rest(event)
    return _split_long_note(event)


def _split_long_note(event: Event) -> list[Event]:
    """Render a multi-beat note as beat slots (``1 - - -``), mirroring ``0 0 0 0``."""

    if (
        event.kind != "note"
        or not event.pitches
        or event.duration <= 1
        or event.tuplet_id
        or event.tuplet_count
        or event.tuplet_spans
    ):
        return [event]
    whole = int(event.duration)
    pieces: list[Fraction] = [Fraction(1)] * whole
    remainder = event.duration - whole
    note_dotted = event.dotted if remainder > 0 else 0
    if remainder > 0 and note_dotted == 0:
        pieces.append(remainder)
    result: list[Event] = []
    cursor = event.start
    for index, piece in enumerate(pieces):
        if index == 0:
            result.append(
                replace(event, duration=piece, dotted=note_dotted, start=cursor)
            )
        else:
            result.append(
                Event(
                    kind="extension",
                    duration=piece,
                    start=cursor,
                    voice=event.voice,
                    staff=event.staff,
                    source_token="-",
                )
            )
        if cursor is not None:
            cursor += piece
    return result


def _split_long_rest(event: Event) -> list[Event]:
    """Render a multi-beat rest as repeated quarter rests (0 0 0, not 0 - -)."""

    if (
        event.kind != "rest"
        or event.duration <= 1
        or _is_dotted_quarter_rest(event)
        or event.tuplet_id
        or event.tuplet_count
        or event.tuplet_spans
    ):
        return [event]
    whole = int(event.duration)
    pieces: list[Fraction] = [Fraction(1)] * whole
    remainder = event.duration - whole
    if remainder > 0:
        pieces.append(remainder)
    result: list[Event] = []
    cursor = event.start
    for index, piece in enumerate(pieces):
        if index == 0:
            result.append(replace(event, duration=piece, dotted=0, start=cursor))
        else:
            result.append(
                Event(
                    kind="rest",
                    duration=piece,
                    dotted=_rest_piece_dots(piece),
                    start=cursor,
                    voice=event.voice,
                    staff=event.staff,
                    generated=event.generated,
                    measure_rest=event.measure_rest,
                )
            )
        if cursor is not None:
            cursor += piece
    return result


def _rest_piece_dots(duration: Fraction) -> int:
    for dots in range(1, 4):
        base = duration / (2 - Fraction(1, 2**dots))
        if 0 < base < 1 and is_notatable_duration(base):
            return dots
    return 0


def _text_width(text: str, font_size: float) -> float:
    return font_registry().measure(text, font_size)


def _sheared_text_ink(ink: InkBox, shear_x: float) -> InkBox:
    top_shift = shear_x * ink.top
    bottom_shift = shear_x * ink.bottom
    return InkBox(
        ink.left + min(top_shift, bottom_shift),
        ink.top,
        ink.right + max(top_shift, bottom_shift),
        ink.bottom,
    )


def _text(
    cls: str,
    x: float,
    y: float,
    value: str,
    size: float,
    *,
    anchor: Literal["start", "middle", "end"] = "start",
    scale_x: float = 1.0,
    scale_y: float = 1.0,
    shear_x: float = 0.0,
    font: FontFace | None = None,
    weight: int | None = None,
    attrs: dict[str, str | float | int] | None = None,
    interaction_bbox: BBox | None = None,
    glyph_text: str | None = None,
) -> SceneNode:
    node_attrs: dict[str, str | float | int] = {
        "class": cls,
        "x": x,
        "y": y,
        "font-size": size,
        "text-anchor": anchor,
    }
    if font is not None:
        node_attrs["data-font-face"] = font
    if weight is not None:
        node_attrs["data-font-weight"] = weight
    weight = weight if weight is not None else publication_text_weight(cls)
    font = font or publication_text_font(cls)
    registry = font_registry()
    ink_value = glyph_text or value
    ink_left, ink_top, ink_right, ink_bottom = registry.ink_bounds(
        ink_value, size, weight, font=font
    )
    advance = registry.measure(ink_value, size, weight, font=font)
    offset = (
        -advance * scale_x / 2
        if anchor == "middle"
        else -advance * scale_x
        if anchor == "end"
        else 0.0
    )
    local_ink = InkBox(
        offset + ink_left * scale_x,
        ink_top * scale_y,
        offset + ink_right * scale_x,
        ink_bottom * scale_y,
    )
    if shear_x:
        local_ink = _sheared_text_ink(local_ink, shear_x)
        node_attrs["data-shear-x"] = shear_x
    ink = BBox(x + local_ink.left, y + local_ink.top, local_ink.width, local_ink.height)
    node_attrs["data-bbox"] = (interaction_bbox or ink).as_data()
    if scale_x != 1.0:
        node_attrs["data-scale-x"] = scale_x
    if scale_y != 1.0:
        node_attrs["data-scale-y"] = scale_y
    node_attrs.update(attrs or {})
    return SceneNode(
        "text",
        node_attrs,
        value,
        geometry_bbox=ink if interaction_bbox is not None else None,
        glyph_text=glyph_text,
    )


def _semantic_attrs(role: str, source_ids: list[str]) -> dict[str, str]:
    unique = list(dict.fromkeys(source_id for source_id in source_ids if source_id))
    if not unique:
        return {}
    return {"data-source-role": role, "data-source-ids": " ".join(unique)}


def _line(
    cls: str, x1: float, y1: float, x2: float, y2: float, width: float
) -> SceneNode:
    return SceneNode(
        "line",
        {"class": cls, "x1": x1, "y1": y1, "x2": x2, "y2": y2, "stroke-width": width},
    )


def _circle(
    cls: str,
    cx: float,
    cy: float,
    radius: float,
    fill: bool = False,
    attrs: dict[str, str | float | int] | None = None,
) -> SceneNode:
    node_attrs: dict[str, str | float | int] = {
        "class": cls,
        "cx": cx,
        "cy": cy,
        "r": radius,
    }
    if fill:
        node_attrs["fill"] = "#171717"
    node_attrs.update(attrs or {})
    return SceneNode("circle", node_attrs)
