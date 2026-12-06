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
from typing import Any, Literal, cast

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
from ....domain.voices import (
    LaneKey,
    events_are_polyphonic,
    group_event_lanes,
    lane_key,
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
from .fonts import NOTE_LAYOUT_WEIGHT, font_registry, publication_text_weight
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
    PitchLayout,
    _duration_extension_start,
    _dynamic_baseline,
    _event_attachment_bottom,
    _rhythm_line_count,
    mark_layouts,
    measure_event_ink,
    lyric_text_box,
    pitch_layouts,
    chord_needs_layered_rhythm,
    duration_dot_boxes,
    duration_extension_y,
    measure_event_layout,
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
    duration_spring,
    measure_spacing,
)
from .mark_graphics import build_mark_graphic
from .qa import check_scene_geometry
from .scene import BBox, MeasureBox, PublicationScene, SceneNode
from .style import PublicationStyle
from .svg_backend import scene_to_svg


_PitchOverrides = dict[tuple[LaneKey, Fraction], tuple[PitchLayout, ...]]
_MEASURE_ATTRIBUTE_INSET = 8.0
_THICK_BARLINE_STROKE = 4.5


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
    attributes: dict[int, tuple[str, str]] = field(default_factory=dict)
    tempo_change: bool = False
    edge_left: float = 0.0
    edge_right: float = 0.0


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
    number_baseline: float = -9.0
    attributes: dict[int, tuple[tuple[str, float], ...]] = field(default_factory=dict)
    pitch_overrides: dict[int, _PitchOverrides] = field(default_factory=dict)
    name: _PartLabel | None = None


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
    rhythm_layer: int | None = None
    continuation_start: bool = False
    notation_boxes: tuple[BBox, ...] = ()
    attachment_bottom: float | None = None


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
        cells = _build_cells(
            parts,
            style,
            spacing_cache=plan_cache if plan_cache is not None else out_cache,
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
        part_groups = _part_groups(parts)
        part_names = (
            {
                start: re.sub(
                    r"\s*\(\s*staff\s*\d+\s*\)\s*$",
                    "",
                    _part_name(parts, start),
                    flags=re.I,
                ).strip()
                for start, _ in part_groups
            }
            if part_count > 1
            else {}
        )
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
            part_names=part_names,
            ending_spans_by_part=ending_spans_by_part,
            show_measure_numbers=show_measure_numbers,
            measure_number_mode=measure_number_mode,
            layout_cache=plan_cache if plan_cache is not None else out_cache,
        )
        fixed_layout = bool(style.measures_per_system)
        if systems and first_header and not fit_content_height:
            first_system = systems[0]
            first_height = (
                _fixed_systems_height(
                    [first_system], style, style.base_staff_height + style.system_gap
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
                    systems, style, style.base_staff_height + style.system_gap
                )
            else:
                content_height = sum(system.height for system in systems)
                content_height += max(0, len(systems) - 1) * style.system_gap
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
        if fixed_layout:
            _, pages = _solve_fixed_pagination(systems, style, show_title=first_header)
        else:
            pages = _paginate(
                systems,
                style,
                show_title=first_header,
                balance_tail=style.balance_systems and not fit_content_height,
            )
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
            page_pitches = (
                _fixed_draw_pitches(
                    page_systems,
                    style,
                    style.base_staff_height + style.system_gap,
                    first_page=page_index == 0 and first_header,
                    fit_content_height=fit_content_height,
                )
                if fixed_layout
                else None
            )
            page_gap = (
                None
                if fixed_layout
                else _page_system_gap(
                    page_systems,
                    style,
                    page_index=page_index,
                    page_count=page_count,
                    show_title=first_header,
                    fit_content_height=fit_content_height,
                )
            )
            y = style.margin_top + (
                style.first_system_header_height
                if page_index == 0 and first_header
                else style.continuation_system_header_height
            )
            baseline = (
                y + _vertical_metrics(page_systems[0], style).above
                if fixed_layout and page_systems
                else None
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
            for system_index, system in enumerate(page_systems):
                system_y = (
                    baseline - _vertical_metrics(system, style).baseline_offset
                    if fixed_layout and baseline is not None
                    else y
                )
                draw_y = system_y + system.top_reserve
                row_cells = tuple(cell.index for cell in system.cells)
                signature = row_signature(
                    measures=[
                        m for cell in system.cells for m in cell.measures
                    ],
                    widths=tuple(system.widths),
                    height=system.height,
                    top_reserve=system.top_reserve,
                    parts=[
                        (p.offset, p.height, p.bar_top, p.bar_bottom)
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
                    },
                    part_profiles=[
                        parts[i][0].instrument_profile
                        for i in range(len(parts))
                        if parts[i]
                    ],
                    ending_spans=ending_spans_by_part,
                    playback_slice=(
                        [playback_groups.get(i) for i in row_cells],
                        [
                            boundaries[i]
                            for i in row_cells
                            if i < len(boundaries)
                        ],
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
                                    copy.deepcopy(state)
                                    for state in document_spanners
                                ],
                            ),
                        )
                _append_ranges(page_ranges, system.cells)
                if fixed_layout:
                    if system_index < len(page_pitches):
                        baseline = cast(float, baseline) + page_pitches[system_index]
                else:
                    y += system.height + cast(float, page_gap)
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
                plan_cache.get_page_svg(page_key)
                if plan_cache is not None
                else None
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
        part_groups = _part_groups(parts)
        starts_with_repeat = bool(system.cells) and any(
            measure is not None and measure.repeat_start
            for measure in system.cells[0].measures
        )
        connector_x, brace_x, compact_brace, repeat_x = _opening_geometry(
            style,
            part_count > 1,
            any(end - start > 1 for start, end in part_groups),
            starts_with_repeat,
        )
        if part_count > 1:
            scene.add(
                _line(
                    "system-connector",
                    connector_x,
                    y + system.parts[0].offset + system.parts[0].bar_top,
                    connector_x,
                    y + system.parts[-1].offset + system.parts[-1].bar_bottom,
                    style.stroke_width,
                )
            )
        for group_start, group_end in part_groups:
            if group_end - group_start < 2:
                continue
            group_top = (
                y + system.parts[group_start].offset + system.parts[group_start].bar_top
            )
            group_bottom = (
                y
                + system.parts[group_end - 1].offset
                + system.parts[group_end - 1].bar_bottom
            )
            if compact_brace:
                end_x = brace_x + 2.0
                path = f"M {end_x:g} {group_top:g} H {brace_x:g} V {group_bottom:g} H {end_x:g}"
                ink = BBox(
                    brace_x - 0.7, group_top - 0.7, 3.4, group_bottom - group_top + 1.4
                )
            else:
                path = _brace_path(brace_x, group_top, group_bottom)
                ink = None
            scene.add(
                SceneNode(
                    "path",
                    {
                        "class": "system-bracket group-brace",
                        "d": path,
                        "stroke-width": 1.4 if compact_brace else 2.2,
                    },
                    geometry_bbox=ink,
                )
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
                        group_end = next(
                            end for start, end in part_groups if start == part_index
                        )
                        name_y = (
                            staff_y + y + system.parts[group_end - 1].offset
                        ) / 2 + 30
                        scene.add(
                            _text(
                                "part-name",
                                x - 30,
                                name_y,
                                name.text,
                                name.size,
                                anchor="end",
                            )
                        )
                if measure is None:
                    part = system.parts[part_index]
                    edge = _inset_barline(
                        x + width, style.page_width, style.stroke_width
                    )
                    scene.add(
                        _line(
                            "measure",
                            edge,
                            staff_y + part.bar_top,
                            edge,
                            staff_y + part.bar_bottom,
                            style.stroke_width,
                        )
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
                    draw_start_bar=False,
                    repeat_start_x=repeat_x if cell_index == 0 else None,
                    attributes=system.parts[part_index].attributes.get(cell.index, ()),
                    pitch_overrides=system.parts[part_index].pitch_overrides.get(
                        cell.index
                    ),
                    draw_tempo=part_index == 0 and cell.tempo_change,
                    draw_terminal=(
                        cell.index == len(_flatten_measures(parts[part_index])) - 1
                    ),
                    draw_end_bar=(
                        cell.index + 1 >= len(_flatten_measures(parts[part_index]))
                        or not _flatten_measures(parts[part_index])[
                            cell.index + 1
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
                    part_layout=system.parts[part_index],
                    common_shortest=common_shortest,
                    instrument_profile=parts[part_index][0].instrument_profile,
                    tuplet_lanes=tuplet_lanes,
                )
                _register_measure_box(
                    scene,
                    index=cell.index,
                    part_index=part_index,
                    x=x,
                    width=width,
                    bar_top=staff_y + system.parts[part_index].bar_top,
                    bar_bottom=staff_y + system.parts[part_index].bar_bottom,
                    nodes=scene.nodes[node_start:],
                )
            x += width
        for part_index, open_state in enumerate(spanners):
            staff_y = y + system.parts[part_index].offset
            _finish_spanners(scene, open_state, x, staff_y, style)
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
                    width = 1.4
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
        draw_start_bar: bool,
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
        common_shortest: Fraction | None = None,
        instrument_profile: InstrumentProfile = "general",
    ) -> int:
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
        start_bar_x = repeat_start_x if repeat_start_x is not None else x
        start_bar_x = _inset_barline(
            start_bar_x, style.page_width, _THICK_BARLINE_STROKE
        )
        end_bar_x = _inset_barline(x + width, style.page_width, _THICK_BARLINE_STROKE)
        if draw_start_bar or measure.repeat_start:
            _draw_barline(
                scene,
                start_bar_x if measure.repeat_start else x,
                y + bar_top,
                y + bar_bottom,
                style,
                kind="repeat-start" if measure.repeat_start else "normal",
            )
        if draw_number:
            scene.add(
                _text(
                    "measure-no",
                    x + 7,
                    y
                    + (
                        part_layout.number_baseline if part_layout is not None else -9.0
                    ),
                    str(measure.display_number),
                    style.measure_number_size,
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
                )
            )
        if draw_tempo and measure.tempo is not None:
            label = f"♩={measure.tempo}"
            left = x + 7
            if draw_number:
                left += (
                    font_registry().measure(
                        str(measure.display_number), style.measure_number_size
                    )
                    + 6
                )
            right = x + width - 7
            if repeat_count > 1:
                right -= (
                    font_registry().measure(
                        f"*{repeat_count}", style.measure_number_size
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
                )
            )
        # 跳房子括号由 _draw_ending_brackets 在系统级统一绘制（跨小节连线、
        # 跨系统续接），这里不再按小节单独画。
        anchors: list[_Anchor] = []
        # The shared profile reserves notation/attachment ink once. Derived
        # rhythm spans are clipped to these same measure boundaries.
        repeat_dot_offset = min(12.0, max(10.0, style.barline_gutter - 3.0))
        clip_left = x + max(
            style.barline_gutter,
            start_bar_x - x + repeat_dot_offset + 3.0 if measure.repeat_start else 0.0,
        )
        clip_right = (
            x
            + width
            - max(
                style.barline_gutter,
                x + width - end_bar_x + repeat_dot_offset + 3.0
                if measure.repeat_end
                else 0.0,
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
            # 复调小节：每条声线独立成行，共享小节线；跨声线用 union onset
            # 对齐（与多声部 shared_positions 同一机制），同一时刻各声线同 x。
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
            lyric_offset = part_layout.text_offset if part_layout is not None else 0.0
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
                    playback_tick_offset=playback_tick_offset,
                    part_index=part_index,
                    spanners=spanners,
                    lane=key,
                    measure_left=x,
                    measure_right=x + width,
                    # lane 1 的歌词/力度移到所有声线之下，避免与 lane 2 数字重叠
                    subtext_offset=max(0.0, lyric_offset - baseline_offset),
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
        repeat_center = (bar_top + bar_bottom) / 2
        if measure.repeat_start:
            scene.add(
                _circle(
                    "repeat-dot",
                    start_bar_x + repeat_dot_offset,
                    y + repeat_center - 7,
                    2.3,
                    fill=True,
                )
            )
            scene.add(
                _circle(
                    "repeat-dot",
                    start_bar_x + repeat_dot_offset,
                    y + repeat_center + 7,
                    2.3,
                    fill=True,
                )
            )
        if measure.repeat_end:
            scene.add(
                _circle(
                    "repeat-dot",
                    end_bar_x - repeat_dot_offset,
                    y + repeat_center - 7,
                    2.3,
                    fill=True,
                )
            )
            scene.add(
                _circle(
                    "repeat-dot",
                    end_bar_x - repeat_dot_offset,
                    y + repeat_center + 7,
                    2.3,
                    fill=True,
                )
            )
        if draw_end_bar:
            _draw_barline(
                scene,
                x + width,
                y + bar_top,
                y + bar_bottom,
                style,
                kind=(
                    "repeat-end"
                    if measure.repeat_end
                    else ("terminal" if draw_terminal else "normal")
                ),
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


def _opening_geometry(
    style: PublicationStyle, multipart: bool, grouped: bool, repeat: bool
) -> tuple[float, float, bool, float]:
    left = style.margin_left
    half_stroke = style.stroke_width / 2
    repeat_shift = _THICK_BARLINE_STROKE / 2 + half_stroke if repeat else 0.0
    compact = grouped and left < 25.1 + repeat_shift
    brace = max(1.0, left - 10.0) if compact else left - 12.0 - repeat_shift
    minimum_connector = brace + 3.4 + half_stroke if compact else half_stroke
    connector = max(minimum_connector, left - 2.0 - repeat_shift)
    repeat_x = max(left, _THICK_BARLINE_STROKE / 2)
    if repeat and multipart:
        repeat_x = max(
            repeat_x, connector + half_stroke + 2.0 + _THICK_BARLINE_STROKE / 2
        )
    return connector, brace, compact, repeat_x


def _draw_barline(
    scene: PublicationScene,
    x: float,
    top: float,
    bottom: float,
    style: PublicationStyle,
    *,
    kind: Literal["normal", "terminal", "repeat-start", "repeat-end"],
) -> None:
    stroke = 1.5 if kind == "normal" else _THICK_BARLINE_STROKE
    x = _inset_barline(x, style.page_width, stroke)
    if kind == "normal":
        scene.add(_line("measure", x, top, x, bottom, 1.5))
        return
    if kind == "terminal":
        scene.add(_line("measure terminal-barline", x - 6, top, x - 6, bottom, 1.5))
        scene.add(
            _line("measure terminal-barline", x, top, x, bottom, _THICK_BARLINE_STROKE)
        )
        return
    if kind == "repeat-start":
        scene.add(
            _line("measure repeat-barline", x, top, x, bottom, _THICK_BARLINE_STROKE)
        )
        scene.add(_line("measure repeat-barline", x + 6, top, x + 6, bottom, 1.5))
        return
    scene.add(_line("measure repeat-barline", x - 6, top, x - 6, bottom, 1.5))
    scene.add(_line("measure repeat-barline", x, top, x, bottom, _THICK_BARLINE_STROKE))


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


def _measure_attribute_box(label: str, style: PublicationStyle) -> InkBox:
    left, top, right, bottom = font_registry().ink_bounds(
        label, style.annotation_size, publication_text_weight("measure-attribute")
    )
    return InkBox(
        _MEASURE_ATTRIBUTE_INSET + left, top, _MEASURE_ATTRIBUTE_INSET + right, bottom
    )


def _place_measure_attributes(
    cell: _Cell,
    part_index: int,
    width: float,
    style: PublicationStyle,
    lane_offsets: dict[LaneKey, float],
    *,
    number_baseline: float | None,
    bar_center: float,
    draw_tempo: bool,
    continuing: bool,
    repeat_shift: float = 0.0,
) -> tuple[tuple[tuple[str, float], ...], float]:
    measure = cell.measures[part_index]
    if measure is None:
        return (), math.inf
    profile = cell.spacing or _spacing_profile(cell.measures, style)
    positions = profile.positions(
        style.barline_gutter + cell.edge_left,
        width - style.barline_gutter - cell.edge_right,
    )
    obstacles: list[InkBox] = []

    def add_label(
        cls: str,
        label: str,
        x: float,
        y: float,
        size: float,
        *,
        anchor: Literal["start", "middle", "end"] = "start",
    ) -> None:
        weight = publication_text_weight(cls)
        left, top, right, bottom = font_registry().ink_bounds(label, size, weight)
        if anchor != "start":
            advance = font_registry().measure(label, size, weight)
            x -= advance / 2 if anchor == "middle" else advance
        obstacles.append(InkBox(x + left, y + top, x + right, y + bottom))

    tempo_left, tempo_right = 7.0, width - 7.0
    if number_baseline is not None:
        number = str(measure.display_number)
        add_label("measure-no", number, 7.0, number_baseline, style.measure_number_size)
        tempo_left += font_registry().measure(number, style.measure_number_size) + 6.0
    if measure.repeat_count > 1:
        repeat = f"*{measure.repeat_count}"
        add_label(
            "repeat-count",
            repeat,
            width - 7.0,
            -9.0,
            style.measure_number_size,
            anchor="end",
        )
        tempo_right -= font_registry().measure(repeat, style.measure_number_size) + 6.0
    if draw_tempo and measure.tempo is not None:
        add_label(
            "tempo-mark",
            f"♩={measure.tempo}",
            (tempo_left + tempo_right) / 2,
            -9.0,
            style.annotation_size,
            anchor="middle",
        )
    if measure.repeat_start:
        dot_x = min(12.0, max(10.0, style.barline_gutter - 3.0)) + repeat_shift
        for dot_y in (bar_center - 7.0, bar_center + 7.0):
            obstacles.append(InkBox(dot_x - 2.3, dot_y - 2.3, dot_x + 2.3, dot_y + 2.3))

    for event in _visual_events(measure):
        x = positions[event.start or Fraction(0)]
        y = style.event_baseline + lane_offsets.get(lane_key(event), 0.0)
        event_layout = measure_event_layout(event, style)
        for part in event_layout.parts:
            box = part.ink_box
            obstacles.append(
                InkBox(x + box.left, y + box.top, x + box.right, y + box.bottom)
            )
        slur = event.slur_start or event.slur_stop
        slide = (
            event.slide_start
            or event.slide_stop
            or event.trill_start
            or event.trill_stop
        )
        reserve = _tuplet_reserve(event, style)
        if slur or continuing:
            reserve += max(30.0, style.slur_height) + style.spanner_base_clearance
        if slide:
            reserve += _slide_above_reserve(style)
        if reserve:
            top = y + event_layout.ink_box.top
            obstacles.append(InkBox(0.0, top - reserve, width, top))

    labels = cell.attributes[part_index]
    combined = "  ".join(labels)
    lines = (
        (combined,)
        if _measure_attribute_box(combined, style).right <= width - 4.0
        else labels
    )
    placements = []
    top = math.inf
    clearance = style.event_clearance
    for label in reversed(lines):
        box = _measure_attribute_box(label, style)
        baseline = 9.0
        for obstacle in sorted(obstacles, key=lambda item: item.bottom, reverse=True):
            if (
                box.left < obstacle.right + clearance
                and obstacle.left < box.right + clearance
                and box.top + baseline < obstacle.bottom + clearance
                and obstacle.top < box.bottom + baseline + clearance
            ):
                baseline = obstacle.top - box.bottom - clearance
        placed = InkBox(box.left, box.top + baseline, box.right, box.bottom + baseline)
        obstacles.append(placed)
        placements.append((label, baseline))
        top = min(top, placed.top)
    return tuple(reversed(placements)), top


def _tempo_header_min_width(measure: Measure, style: PublicationStyle) -> float:
    labels = [
        str(measure.display_number),
        f"♩={measure.tempo}",
    ]
    if measure.repeat_count > 1:
        labels.append(f"*{measure.repeat_count}")
    widths = [font_registry().measure(label, style.annotation_size) for label in labels]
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
) -> list[_Cell]:
    part_measures = [_flatten_measures(part) for part in parts]
    cells = []
    for index in range(max((len(items) for items in part_measures), default=0)):
        measures = [
            items[index] if index < len(items) else None for items in part_measures
        ]
        present = [measure for measure in measures if measure is not None]
        cells.append(
            _Cell(
                index,
                measures,
                style.minimum_measure_width,
                forced_system=any(measure.new_system for measure in present),
                forced_page=any(measure.new_page for measure in present),
            )
        )
    shortest = _system_common_shortest_duration(cells)
    grouped = any(end - start > 1 for start, end in _part_groups(parts))
    repeat_x = _opening_geometry(style, len(parts) > 1, grouped, True)[3]
    # The style is identical for every cell, so hash it once per layout.
    style_key = repr(style) if spacing_cache is not None else ""
    for cell in cells:
        profile = _cached_spacing_profile(
            spacing_cache, cell.measures, style, style_key, shortest
        )
        cell.spacing = profile
        repeat_dot_offset = min(12.0, max(10.0, style.barline_gutter - 3.0))
        if repeat_x > style.margin_left + 1e-6 and any(
            m is not None and m.repeat_start for m in cell.measures
        ):
            cell.edge_left = max(
                0.0,
                repeat_x
                - style.margin_left
                + repeat_dot_offset
                + 3.0
                - style.barline_gutter,
            )
        end_shift = _THICK_BARLINE_STROKE / 2 - style.margin_right
        if end_shift > 0:
            if any(m is not None and m.repeat_end for m in cell.measures):
                cell.edge_right = max(
                    0.0, end_shift + repeat_dot_offset + 3.0 - style.barline_gutter
                )
            elif any(cell.index == len(measures) - 1 for measures in part_measures):
                cell.edge_right = max(0.0, end_shift + 6.75 - style.barline_gutter)
        gutters = 2 * style.barline_gutter + cell.edge_left + cell.edge_right
        cell.minimum_width = profile.minimum_width + gutters
        if cell.index:
            for part_index, measure in enumerate(cell.measures):
                if measure is None:
                    continue
                labels = _measure_attribute_labels(measure)
                if labels != _measure_attribute_labels(
                    part_measures[part_index][cell.index - 1]
                ):
                    cell.attributes[part_index] = labels
                    cell.minimum_width = max(
                        cell.minimum_width,
                        max(
                            _measure_attribute_box(label, style).right
                            for label in labels
                        )
                        + 4.0,
                    )
        cell.width = max(
            style.minimum_measure_width,
            cell.minimum_width,
            profile.natural_width + gutters,
        )
        if 0 < cell.index < len(part_measures[0]):
            current = part_measures[0][cell.index]
            previous = part_measures[0][cell.index - 1]
            cell.tempo_change = current.tempo != previous.tempo
            if cell.tempo_change:
                cell.width = max(cell.width, _tempo_header_min_width(current, style))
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


def _intrinsic_measure_width(measure: Measure, style: PublicationStyle) -> float:
    profile = _spacing_profile([measure], style)
    return max(
        style.minimum_measure_width, profile.natural_width + 2 * style.barline_gutter
    )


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
                scale = style.chord_rhythm_scale if event.is_chord else 1.0
                parts.append(
                    VisualPart(
                        "rhythm-edge", InkBox(-extent * scale, 0, extent * scale, 0)
                    )
                )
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


def _duration_spring(
    duration: Fraction, common_shortest: Fraction, style: PublicationStyle
) -> float:
    return duration_spring(duration, common_shortest, style)


def _rhythm_edge_padding(
    events: list[Event], style: PublicationStyle
) -> tuple[float, float]:
    """Return the side room the outer events need for their rhythm lines.

    ``measure_event_ink`` no longer reserves the rhythm line's side extent as
    per-event horizontal ink, so the outermost event centres must stay far
    enough inside the measure for the shared line to be drawn without being
    clipped. Positioning uses these paddings; the clip limits stay at the
    barline gutter so the line may still reach into it.
    """
    if not events:
        return 0.0, 0.0
    extent = style.rhythm_line_side_extent
    left = extent if _rhythm_line_count(events[0]) > 0 else 0.0
    right = extent if _rhythm_line_count(events[-1]) > 0 else 0.0
    return left, right


def _beat_boundaries(measure: Measure) -> list[Fraction]:
    return beat_group_boundaries(measure)


def _event_visual_extents(
    event: Event, style: PublicationStyle
) -> tuple[float, float, float, float]:
    box = measure_event_ink(event, style)
    return box.left, box.right, box.top, box.bottom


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
    part_names: dict[int, str] | None = None,
    ending_spans_by_part: list[list[EndingSpan]] | None = None,
    show_measure_numbers: bool = True,
    measure_number_mode: MeasureNumberMode = "all",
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
            part_names=part_names if row_index == 0 else None,
            ending_spans_by_part=ending_spans_by_part,
            show_measure_numbers=show_measure_numbers,
            measure_number_mode=measure_number_mode,
            continuing_spanners=continuation_states[start],
        )
        top_reserve = max(
            0.0,
            -min(
                (layout.offset + layout.top_ink for layout in layouts),
                default=0.0,
            ),
        )
        height = (
            top_reserve + layouts[-1].offset + layouts[-1].height if layouts else 0.0
        )
        system = _System(
            row,
            widths,
            height,
            force_page_before=bool(row and row[0].forced_page),
            parts=layouts,
            top_reserve=top_reserve,
            continuing_spanners=continuation_states[start],
        )
        if measures_per_system and len(layouts) > 1:
            _compact_fixed_parts(
                system,
                style,
                part_groups or [],
                show_measure_numbers=show_measure_numbers,
            )
        system.vertical = _system_vertical_metrics(
            system, style, show_measure_numbers=show_measure_numbers
        )
        if measures_per_system:
            system.height = max(
                system.height,
                system.vertical.baseline_offset
                + system.vertical.below
                + style.system_bottom_reserve,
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
    part_names: dict[int, str] | None = None,
    ending_spans_by_part: list[list[EndingSpan]] | None = None,
    show_measure_numbers: bool = True,
    measure_number_mode: MeasureNumberMode = "all",
    continuing_spanners: set[tuple[int, str]] | None = None,
) -> list[_PartLayout]:
    layouts: list[_PartLayout] = []
    cursor = 0.0
    starts_with_repeat = any(
        m is not None and m.repeat_start for m in cells[0].measures
    )
    connector, _, _, repeat_x = _opening_geometry(
        style,
        len(part_keys) > 1,
        any(end - start > 1 for start, end in part_groups or ()),
        starts_with_repeat,
    )
    opening_repeat = repeat_x - style.margin_left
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
                    replace(event, lyric=None, dynamic=None),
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
                bottom += style.tie_below_clearance + max(
                    4.0, min(12.0, style.tie_height)
                )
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
        probes = [
            _Cell(cell.index, [cell.measures[index]], width)
            for cell, width in zip(cells, widths, strict=True)
            if index < len(cell.measures)
        ]
        extra = _system_extra_height(probes, style)
        height = style.base_staff_height + extra
        if offsets:
            depth = max(
                (
                    style.event_baseline
                    + offsets.get(lane_key(e), 0.0)
                    + measure_event_ink(
                        replace(e, lyric=None, lyrics={}, dynamic=None),
                        style,
                        pitch_rows=adjusted_pitches.get(id(e)),
                    ).bottom
                    for e in visual
                ),
                default=bar_bottom,
            )
            for e in visual:
                if e.dynamic:
                    depth = max(
                        depth,
                        style.event_baseline
                        + text_offset
                        + measure_event_ink(
                            replace(e, lyric=None, lyrics={}),
                            style,
                            pitch_rows=adjusted_pitches.get(id(e)),
                        ).bottom,
                    )
            for measure, width in measures:
                for text in _measure_text_layout(
                    measure, 0.0, width, text_offset, style
                ):
                    depth = max(depth, text.bbox.y + text.bbox.height)
            height = max(
                height,
                depth + style.system_bottom_reserve,
                bar_bottom + style.system_bottom_reserve,
            )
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
        number_bottom = max(
            (
                font_registry().ink_bounds(
                    str(measure.display_number), style.measure_number_size
                )[3]
                for measure, _width in measures
            ),
            default=0.0,
        )
        number_baseline = min(-9.0, top_ink - style.event_clearance - number_bottom)
        attributes = {}
        for column, (cell, width) in enumerate(zip(cells, widths, strict=True)):
            if index not in cell.attributes:
                continue
            placements, ink_top = _place_measure_attributes(
                cell,
                index,
                width,
                style,
                offsets,
                number_baseline=(
                    number_baseline
                    if show_measure_numbers
                    and index == 0
                    and (
                        measure_number_mode == "all"
                        or (measure_number_mode == "row_start" and column == 0)
                    )
                    else None
                ),
                bar_center=(bar_top + bar_bottom) / 2,
                draw_tempo=index == 0 and cell.tempo_change,
                continuing=column == 0
                and any(
                    (index, kind) in (continuing_spanners or ())
                    for kind in ("slur", "slide", "trill")
                ),
                repeat_shift=opening_repeat if column == 0 else 0.0,
            )
            attributes[cell.index] = placements
            top_ink = min(top_ink, ink_top)
        annotation_labels: list[tuple[str, float]] = []
        if show_measure_numbers and index == 0:
            annotation_labels.extend(
                (str(measure.display_number), style.measure_number_size)
                for measure, _width in measures
            )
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
                label, font_size
            )
            baseline = -9.0 if label.startswith(("*", "♩")) else number_baseline
            annotation_top = min(annotation_top, baseline + ink_top)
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
                if (
                    event.slide_start
                    or event.slide_stop
                    or event.trill_start
                    or event.trill_stop
                ):
                    event_top -= _slide_above_reserve(style)
                event_top -= _tuplet_reserve(event, style)
                content_top = min(content_top, event_top)
            # Measure numbers, repeat counts and tempo share the y - 9 band.
            if style.measures_per_system:
                content_top = min(content_top, annotation_top)
            elif show_measure_numbers or any(
                measure.tempo is not None for measure, _width in measures
            ):
                content_top = min(content_top, -21.0)
            ending_bracket_offset = max(
                22.0,
                style.ending_hook_depth + style.ending_clearance - content_top,
            )
            label_ink_top = min(
                font_registry().ink_bounds(
                    ending_display_label(span.number), style.annotation_size
                )[0]
                for span in part_spans
            )
            ending_top = -ending_bracket_offset - style.ending_label_gap + label_ink_top
            top_ink = min(top_ink, ending_top)
        label = None
        if part_names and (name := part_names.get(index)):
            name_x = style.margin_left - 30.0
            advance = font_registry().measure(name, style.part_name_size, 500)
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
                    bar_top - max(style.stroke_width, _THICK_BARLINE_STROKE) / 2,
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
                        line, style.part_name_size, 500
                    )
                    baseline = label_bottom - style.event_clearance - ink_bottom
                    level.append((line, baseline))
                    label_bottom = baseline + ink_top
                top_ink = min(top_ink, label_bottom)
                label = _PartLabel(
                    name, style.part_name_size, tuple(reversed(level)), label_left
                )
        if index:
            cursor += max(0.0, -top_ink)
        layouts.append(
            _PartLayout(
                cursor,
                offsets,
                bar_top,
                bar_bottom,
                height,
                text_offset,
                top_ink,
                ending_bracket_offset,
                number_baseline,
                attributes,
                pitch_overrides,
                label,
            )
        )
        if index + 1 < len(part_keys):
            same_group = any(
                group_start <= index < group_end - 1
                for group_start, group_end in (part_groups or [])
            )
            cursor += height + (
                min(style.part_gap, 8.0)
                if same_group and not style.part_gap_is_absolute
                else style.part_gap
            )
        else:
            cursor += height
    return layouts


def _compact_fixed_parts(
    system: _System,
    style: PublicationStyle,
    groups: list[tuple[int, int]],
    *,
    show_measure_numbers: bool,
) -> None:
    """Pack visible envelopes, not rectangular rows with duplicated reserves."""
    bounds = [
        _part_vertical_envelope(
            system, index, style, show_measure_numbers=show_measure_numbers
        )
        for index in range(len(system.parts))
    ]
    for index, (part, (top, bottom)) in enumerate(
        zip(system.parts, bounds, strict=True)
    ):
        if index == 0:
            part.offset = 0.0
        else:
            previous = system.parts[index - 1]
            same_group = any(start <= index - 1 < end - 1 for start, end in groups)
            clearance = style.note_size * (0.45 if same_group else 0.85)
            baseline_floor = style.note_size * (1.8 if same_group else 2.2)
            safe_distance = max(
                baseline_floor,
                bounds[index - 1][1] + clearance - top,
            )
            part.offset = previous.offset + safe_distance + style.part_gap
        part.top_ink = top
        part.height = max(0.0, bottom)
    system.top_reserve = max(
        0.0,
        -min(
            part.offset + top
            for part, (top, _bottom) in zip(system.parts, bounds, strict=True)
        ),
    )
    system.height = system.top_reserve + system.parts[-1].offset + bounds[-1][1]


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
    bar_stroke = max(style.stroke_width, _THICK_BARLINE_STROKE) / 2
    staff_y = 0.0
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
        bottom = max(
            bottom,
            staff_y
            + style.event_baseline
            + style.note_size
            + 2 * style.rhythm_dot_step
            + style.tie_below_clearance
            + max(4.0, min(12.0, style.tie_height)),
        )
    top = min(
        top,
        staff_y + part.top_ink,
        staff_y + part.bar_top - bar_stroke,
    )
    bottom = max(bottom, staff_y + part.bar_bottom + bar_stroke)

    if len(system.parts) > 1:
        # Part names share the staff_y + 30 baseline. Cover both CJK and
        # Latin ascenders/descenders without depending on a custom name.
        _left, ink_top, _right, ink_bottom = font_registry().ink_bounds(
            "声部 1Ag", style.part_name_size
        )
        top = min(top, staff_y + 30 + ink_top)
        bottom = max(bottom, staff_y + 30 + ink_bottom)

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
                label, font_size
            )
            baseline = -9.0 if label.startswith(("*", "♩")) else part.number_baseline
            top = min(top, staff_y + baseline + ink_top)
            bottom = max(bottom, staff_y + baseline + ink_bottom)

        for event in _visual_events(measure):
            lane_offset = part.lanes.get(lane_key(event), 0.0) if part.lanes else 0.0
            subtext_offset = (
                max(0.0, part.text_offset - lane_offset) if part.lanes else 0.0
            )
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
            if event.tie_start or event.tie_stop:
                tie_bottom = (
                    event_baseline
                    + _event_attachment_bottom(event, style, pitch_rows=pitch_rows)
                    + style.tie_below_clearance
                    + max(4.0, min(12.0, style.tie_height))
                )
                bottom = max(bottom, tie_bottom)

        text_y = staff_y + part.text_offset
        for layout in _measure_text_layout(
            measure, 0.0, width, text_y, style, pitch_overrides=pitch_overrides
        ):
            top = min(top, layout.bbox.y)
            bottom = max(bottom, layout.bbox.y + layout.bbox.height)
    return top, bottom


def _system_vertical_metrics(
    system: _System,
    style: PublicationStyle,
    *,
    show_measure_numbers: bool,
) -> _SystemVerticalMetrics:
    """Measure a system's complete vertical envelope before page placement."""

    if not system.parts:
        return _SystemVerticalMetrics(
            style.event_baseline,
            style.event_baseline,
            max(0.0, system.height - style.event_baseline),
        )

    first_part = system.parts[0]
    first_part_events = [
        event
        for cell in system.cells
        if cell.measures and cell.measures[0] is not None
        for event in _visual_events(cell.measures[0])
    ]
    first_lane_key = next(
        (
            key
            for key in first_part.lanes
            if any(lane_key(event) == key for event in first_part_events)
        ),
        None,
    )
    first_lane_offset = first_part.lanes.get(first_lane_key, 0.0)
    baseline_offset = (
        system.top_reserve
        + first_part.offset
        + style.event_baseline
        + first_lane_offset
    )
    top = math.inf
    bottom = -math.inf
    for part_index, part in enumerate(system.parts):
        local_top, local_bottom = _part_vertical_envelope(
            system, part_index, style, show_measure_numbers=show_measure_numbers
        )
        staff_y = system.top_reserve + part.offset
        top = min(top, staff_y + local_top)
        bottom = max(bottom, staff_y + local_bottom)

    if not math.isfinite(top) or not math.isfinite(bottom):
        top = baseline_offset - style.event_baseline
        bottom = baseline_offset + max(0.0, system.height - style.event_baseline)
    return _SystemVerticalMetrics(
        baseline_offset,
        max(0.0, baseline_offset - top),
        max(0.0, bottom - baseline_offset),
    )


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
    # A system boundary must remain clearer than a boundary within the piano.
    clearance = style.system_gap
    if len(left.parts) > 1 or len(right.parts) > 1:
        clearance += style.note_size
    return max(
        minimum,
        _vertical_metrics(left, style).below
        + clearance
        + _vertical_metrics(right, style).above,
    )


def _paginate_fixed(
    systems: list[_System],
    style: PublicationStyle,
    pitch: float,
    *,
    show_title: bool = True,
    compact: bool = False,
) -> list[list[_System]]:
    """Minimize page count, then balance ink occupancy across those pages."""
    count = len(systems)
    if not count:
        return [[]]
    first_header = (
        style.first_system_header_height
        if show_title
        else style.continuation_system_header_height
    )
    bottom = _pagination_bottom(style)
    distances = _fixed_page_pitches(systems, style, pitch)
    reserves = _fixed_gap_reserves(systems, style, distances) if compact else []
    metrics = [_vertical_metrics(system, style) for system in systems]
    best: list[tuple[int, float, int] | None] = [None] * (count + 1)
    best[count] = (0, 0.0, count)
    for start in range(count - 1, -1, -1):
        header = first_header if start == 0 else style.continuation_system_header_height
        available = bottom - style.margin_top - header
        sum_pitches = reserve = 0.0
        for end in range(start + 1, count + 1):
            if end > start + 1 and systems[end - 1].force_page_before:
                break
            if end > start + 1:
                sum_pitches += distances[end - 2]
                if compact:
                    reserve += reserves[end - 2]
            height = metrics[start].above + sum_pitches + metrics[end - 1].below
            # Bound the total reclaimed space as well as the amount per gap.
            page_reserve = min(reserve, 0.5 * style.note_size)
            if height - page_reserve > available + 1e-6:
                break
            tail = best[end]
            if tail is None:
                continue
            slack = max(0.0, available - height)
            penalty = 1000.0 * (slack / max(1.0, available)) ** 2
            if height > available and page_reserve:
                penalty += 5.0 * ((height - available) / page_reserve) ** 2
            # Sparse pages are permitted when needed, but the former flat
            # three-system penalty made a one-system first page win over a
            # balanced split with the same page count.
            if end == start + 1 and tail[0] == 0:
                penalty += 80.0
            option = (tail[0] + 1, penalty + tail[1], end)
            if best[start] is None or option[:2] < best[start][:2]:
                best[start] = option
    if best[0] is None:
        raise RenderError("单个谱表系统超出页面可用高度，请缩小谱面或增大页面")
    pages = []
    start = 0
    while start < count:
        end = best[start][2]
        pages.append(systems[start:end])
        start = end
    return pages


def _solve_fixed_pagination(
    systems: list[_System], style: PublicationStyle, *, show_title: bool
) -> tuple[float, list[list[_System]]]:
    """Paginate with the same local pair distances used by drawing."""
    minimum = style.base_staff_height + style.system_gap
    pages = _paginate_fixed(systems, style, minimum, show_title=show_title)
    if style.balance_systems and len(pages) > 1:
        compact = _paginate_fixed(
            systems, style, minimum, show_title=show_title, compact=True
        )
        if len(compact) < len(pages):
            pages = compact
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
                - style.system_gap,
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
    if not distances or not style.balance_systems or fit_content_height:
        return distances
    header = (
        style.first_system_header_height
        if first_page
        else style.continuation_system_header_height
    )
    available = _pagination_bottom(style) - style.margin_top - header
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
    base_gap = style.system_gap
    if fit_content_height or not style.balance_systems or len(page_systems) <= 1:
        return base_gap
    header_height = (
        style.first_system_header_height
        if page_index == 0 and show_title
        else style.continuation_system_header_height
    )
    available = _pagination_bottom(style) - style.margin_top - header_height
    used = sum(system.height for system in page_systems)
    used += (len(page_systems) - 1) * base_gap
    return base_gap + _balanced_extra(
        used, available, len(page_systems) - 1, style.max_system_fill_extra
    )


def _paginate(
    systems: list[_System],
    style: PublicationStyle,
    *,
    show_title: bool = True,
    balance_tail: bool = False,
) -> list[list[_System]]:
    pages: list[list[_System]] = []
    current: list[_System] = []
    used = style.margin_top + (
        style.first_system_header_height
        if show_title
        else style.continuation_system_header_height
    )
    content_bottom = _pagination_bottom(style)
    for system in systems:
        required = system.height + (style.system_gap if current else 0)
        if current and (used + required > content_bottom or system.force_page_before):
            pages.append(current)
            current = []
            used = style.margin_top + style.continuation_system_header_height
            required = system.height
        if used + required > content_bottom + 1e-6:
            raise RenderError("单个谱表系统超出页面可用高度，请缩小谱面或增大页面")
        current.append(system)
        used += required
    if current or not pages:
        pages.append(current)
    if balance_tail:
        _balance_free_tail_pages(pages, style, show_title=show_title)
    return pages


def _balance_free_tail_pages(
    pages: list[list[_System]], style: PublicationStyle, *, show_title: bool
) -> None:
    """Move a page break only at a sparse end of an original page section."""
    bottom = _pagination_bottom(style) - style.margin_top

    def capacity(index: int) -> float:
        return bottom - (
            style.first_system_header_height
            if index == 0 and show_title
            else style.continuation_system_header_height
        )

    def used(rows: list[_System]) -> float:
        return sum(row.height for row in rows) + (len(rows) - 1) * style.system_gap

    for index in range(1, len(pages)):
        left, right = pages[index - 1], pages[index]
        at_section_end = (
            index + 1 == len(pages) or pages[index + 1][0].force_page_before
        )
        if not at_section_end or right[0].force_page_before or len(right) > 2:
            continue
        right_space = capacity(index)
        if len(right) == 2 and used(right) / right_space >= 0.35:
            continue
        left_space = capacity(index - 1)
        imbalance = abs(used(left) / left_space - used(right) / right_space)
        # Moving more systems has lower priority than using both pages evenly.
        best = (imbalance, 0)
        split = len(left)
        combined = left + right
        for stop in range(2, len(combined) - 1):
            before, after = used(combined[:stop]), used(combined[stop:])
            if before > left_space + 1e-6 or after > right_space + 1e-6:
                continue
            distance = abs(before / left_space - after / right_space)
            candidate = (distance, abs(stop - len(left)))
            if candidate < best:
                best, split = candidate, stop
        if split != len(left):
            pages[index - 1], pages[index] = combined[:split], combined[split:]


def _system_extra_height(cells: list[_Cell], style: PublicationStyle) -> float:
    top_extra = 0.0
    bottom_extra = 0.0
    needs_top = False
    needs_bottom = False
    for cell in cells:
        for measure in cell.measures:
            if measure is None:
                continue
            # 复调小节的附加声线占用垂直空间，系统高度按小节级 lane 数加高
            visual = _visual_events(measure)
            lane_groups = _measure_render_lanes(visual)
            if lane_groups is not None:
                bottom_extra = max(
                    bottom_extra,
                    (len(lane_groups) - 1) * style.voice_row_gap,
                )
                needs_bottom = True
            for event in measure.events:
                box = measure_event_ink(event, style)
                top_extra = max(top_extra, max(0.0, -box.top - 29.0))
                bottom_extra = max(bottom_extra, max(0.0, box.bottom - 64.0))
                needs_top = needs_top or bool(
                    event.articulations
                    or event.ornaments
                    or event.technical
                    or event.tuplet_count
                    or event.tuplet_spans
                    or any(pitch.octave > 0 for pitch in event.pitches)
                )
                needs_bottom = needs_bottom or bool(
                    event.dynamic or any(pitch.octave < 0 for pitch in event.pitches)
                )
            text_layouts = _measure_text_layout(measure, 0.0, cell.width, 0.0, style)
            if text_layouts:
                needs_bottom = True
                text_depth = max(
                    layout.bbox.y + layout.bbox.height for layout in text_layouts
                )
                bottom_extra = max(
                    bottom_extra,
                    max(0.0, text_depth - style.base_staff_height),
                )
    return (
        (style.system_top_reserve if needs_top else 0.0)
        + top_extra
        + (style.system_bottom_reserve if needs_bottom else 0.0)
        + bottom_extra
    )


def _ink_width(text: str, size: float, cls: str) -> float:
    left, _, right, _ = font_registry().ink_bounds(
        text, size, publication_text_weight(cls)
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
) -> SceneNode:
    registry = font_registry()
    weight = publication_text_weight(cls)
    ink_left, _, ink_right, _ = registry.ink_bounds(value, size, weight)
    advance = registry.measure(value, size, weight)
    offset = advance / 2 if anchor == "middle" else advance if anchor == "end" else 0.0
    x = max(left - ink_left + offset, min(x, right - ink_right + offset))
    return _text(cls, x, baseline, value, size, anchor=anchor, attrs=attrs)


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
    meta = f"1={score.target_key}    {score.beats}/{score.beat_type}    ♩={score.tempo or DEFAULT_TEMPO}"
    _, meta_top, _, meta_bottom = font_registry().ink_bounds(meta, style.meta_size, 500)
    meta_y = max(top + 78.0, title_bottom + 8.0 - meta_top)
    first = (
        title_node,
        _bounded_text("score-meta", left, meta_y, meta, style.meta_size, left, right),
    )
    first_height = max(style.title_block_height, meta_y + meta_bottom - top + 5.0)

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
                attrs=_semantic_attrs(
                    "note", event.source_roles.get("note", source_ids)
                ),
            )
        )
    else:
        rows = pitch_layouts(event, style) if pitch_rows is None else pitch_rows
        for pitch_index, row in enumerate(rows):
            _draw_pitch(
                group, style, event, row.pitch, pitch_index, x, y + row.y, row=row
            )
    _draw_grace_notes(group, event, x, y, style)
    _draw_duration(group, event, x, y, style, right_limit=right_limit)
    if event.dynamic:
        dynamic_baseline = (
            _dynamic_baseline(event, style, pitch_rows=pitch_rows) + subtext_offset
        )
        group.children.append(
            _text(
                "dynamic",
                x,
                y + dynamic_baseline,
                event.dynamic,
                style.annotation_size,
                anchor="middle",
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
    attachment_bottom = (
        _event_attachment_bottom(event, style, pitch_rows=pitch_rows)
        if pitch_rows is not None
        else None
    )
    return _Anchor(
        x,
        y,
        bbox,
        event,
        notation_boxes=notation_boxes,
        attachment_bottom=attachment_bottom,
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

    scale = style.chord_rhythm_scale if event.chorded_extension else 1.0
    left = x - style.extension_line_length * scale / 2
    right = x + style.extension_line_length * scale / 2
    if right_limit is not None:
        right = min(right, right_limit)
    cy = y + duration_extension_y(event, style)
    top = cy - style.stroke_width * scale / 2
    bottom = cy + style.stroke_width * scale / 2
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
            _line("extension-line", left, cy, right, cy, style.stroke_width * scale)
        )
    scene.add(group)
    return _Anchor(x, y, bbox, event), False


def _draw_pitch(
    group: SceneNode,
    style: PublicationStyle,
    event: Event,
    pitch: JianpuPitch,
    pitch_index: int,
    x: float,
    y: float,
    *,
    row: PitchLayout | None = None,
) -> None:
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
    accidental = _accidental_text(pitch)
    chorded = len(event.pitches) > 1
    glyph_scale_x = style.chord_scale_x if chorded else 1.0
    glyph_scale_y = style.chord_scale_y if chorded else 1.0
    if accidental:
        registry = font_registry()
        note_value = str(max(0, min(7, pitch.degree)))
        note_left, note_top, _note_right, _note_bottom = registry.ink_bounds(
            note_value, style.note_size, NOTE_LAYOUT_WEIGHT
        )
        note_left = (
            note_left
            - registry.measure(note_value, style.note_size, NOTE_LAYOUT_WEIGHT) / 2
        ) * glyph_scale_x
        note_top *= glyph_scale_y
        _acc_left, _acc_top, accidental_right, accidental_bottom = registry.ink_bounds(
            accidental, style.accidental_size
        )
        note_advance = registry.measure(note_value, style.note_size, NOTE_LAYOUT_WEIGHT)
        accidental_advance = registry.measure(accidental, style.accidental_size)
        accidental_right = (accidental_right - accidental_advance / 2) * glyph_scale_x
        accidental_bottom *= glyph_scale_y
        accidental_bottom_target = y + note_top + 3.0
        accidental_x = min(
            x + note_left - style.accidental_clearance - accidental_right,
            x
            - note_advance * glyph_scale_x / 2
            - style.accidental_clearance
            - accidental_advance * glyph_scale_x / 2,
        )
        accidental_y = accidental_bottom_target - accidental_bottom
        group.children.append(
            _text(
                "accidental",
                accidental_x,
                accidental_y,
                accidental,
                style.accidental_size,
                anchor="middle",
                scale_x=glyph_scale_x,
                scale_y=glyph_scale_y,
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
            scale_x=glyph_scale_x,
            scale_y=glyph_scale_y,
            attrs=_semantic_attrs("note", note_ids),
        )
    )
    if pitch.octave:
        if row is None:
            row = next(row for row in pitch_layouts(event, style) if row.pitch is pitch)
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
    duration = event.duration
    chorded = len(event.pitches) > 1
    scale_x = style.chord_rhythm_scale if chorded else 1.0
    scale_y = style.chord_rhythm_scale if chorded else 1.0
    extension_y = y + duration_extension_y(event, style)
    if duration > 1:
        extensions = max(0, math.ceil(float(duration)) - 1)
        extension_start = _duration_extension_start(event, style)
        for index in range(extensions):
            ex1 = x + extension_start + index * style.extension_line_step * scale_x
            ex2 = ex1 + style.extension_line_length * scale_x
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
                    style.stroke_width * scale_y,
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
    layout = grace_layout(event, style)
    if layout is None:
        return
    grace_group = SceneNode(
        "g",
        {
            "class": "grace-notes",
            "data-grace-position": event.grace_position or "before",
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
        row = pitch_layouts(note.event, note.style)[0]
        _draw_pitch(
            grace_group,
            note.style,
            note.event,
            row.pitch,
            0,
            x + note.x,
            y + note.y + row.y,
        )
    start, control, end = layout.connector_points
    grace_group.children.append(
        SceneNode(
            "path",
            {
                "class": "grace-connector",
                "d": (
                    f"M {x + start[0]:g} {y + start[1]:g} "
                    f"Q {x + control[0]:g} {y + control[1]:g} "
                    f"{x + end[0]:g} {y + end[1]:g}"
                ),
                "stroke": "#171717",
                "stroke-width": max(0.9, style.stroke_width * 0.65),
                "fill": "none",
                "stroke-linecap": "round",
            },
        )
    )
    for rhythm in layout.rhythm_boxes:
        grace_group.children.append(
            _line(
                "duration-line grace-rhythm-line",
                x + rhythm.left,
                y + (rhythm.top + rhythm.bottom) / 2,
                x + rhythm.right,
                y + (rhythm.top + rhythm.bottom) / 2,
                rhythm.height,
            )
        )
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
    layered_chords = [
        anchor for anchor in anchors if chord_needs_layered_rhythm(anchor.event)
    ]
    shared_anchors = [anchor for anchor in anchors if anchor not in layered_chords]
    baseline_anchors = [
        anchor
        for anchor in shared_anchors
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
            for anchor in shared_anchors
        ),
        default=0,
    )
    for level in range(1, maximum_level + 1):
        run: list[_Anchor] = []
        for anchor in [*shared_anchors, None]:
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
            shared_anchors,
            level,
            left_limit=left_limit,
            right_limit=right_limit,
            style=style,
            baseline=shared_baseline,
            beat_boundaries=beat_boundaries,
        )
    if layered_chords:
        max_level = max(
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
            for anchor in layered_chords
        )
        for layer in range(max(len(anchor.event.pitches) for anchor in layered_chords)):
            layer_anchors = [
                _Anchor(anchor.x, anchor.y, anchor.bbox, anchor.event, layer)
                for anchor in layered_chords
                if layer < len(anchor.event.pitches)
            ]
            for level in range(1, max_level + 1):
                run: list[_Anchor] = []
                for anchor in [*layer_anchors, None]:
                    eligible = (
                        anchor is not None and _rhythm_line_count(anchor.event) >= level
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
                            beat_boundaries=beat_boundaries,
                        )
                        run = []
                    if eligible and anchor is not None:
                        run = [anchor]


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
                line.attrs.get("data-rhythm-layer"),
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
            layered = chord_needs_layered_rhythm(event)
            clearance = (
                style.chord_attachment_clearance
                if len(rows) > 1
                else style.event_clearance
            )
            previous_bottom = -math.inf
            for index, row in enumerate(rows):
                if row.pitch.octave >= 0:
                    continue
                first = row.octave_boxes[0]
                beam_bottom = max(
                    (
                        bottom
                        for start, stop, bottom, layer in segments
                        if start < anchor.x + first.right
                        and anchor.x + first.left < stop
                        and ((layer == index) if layered else layer is None)
                    ),
                    default=-math.inf,
                )
                shift = max(
                    0.0, max(beam_bottom, previous_bottom) + clearance - first.top
                )
                if shift > 0:
                    rows[index] = replace(
                        row,
                        octave_boxes=tuple(
                            InkBox(
                                box.left, box.top + shift, box.right, box.bottom + shift
                            )
                            for box in row.octave_boxes
                        ),
                    )
                previous_bottom = (
                    rows[index].octave_boxes[-1].bottom if shift else -math.inf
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
    rhythm_scale = (
        max(
            (
                style.chord_rhythm_scale if anchor.event.is_chord else 1.0
                for anchor in anchors
            ),
            default=1.0,
        )
        if style
        else 1.0
    )
    if side_extent is None:
        side_extent = style.rhythm_line_side_extent if style else 12.0
    side_extent *= rhythm_scale
    x1 = anchors[0].x - side_extent
    x2 = anchors[-1].x + side_extent
    if left_limit is not None:
        x1 = max(x1, left_limit)
    if right_limit is not None:
        x2 = min(x2, right_limit)
    if x2 <= x1:
        return
    stroke_width = (style.rhythm_line_stroke_width if style else 1.8) * rhythm_scale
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
    if anchors[0].rhythm_layer is not None:
        node.attrs["data-rhythm-layer"] = anchors[0].rhythm_layer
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
    rhythm_scale = (
        max(
            (
                style.chord_rhythm_scale if anchor.event.is_chord else 1.0
                for anchor in anchors
            ),
            default=1.0,
        )
        if style
        else 1.0
    )
    line_baseline = (
        baseline
        if baseline is not None
        else max(_rhythm_line_base(anchor, style) for anchor in anchors)
    ) + (level - 1) * (style.rhythm_line_level_step if style else 6.0) * rhythm_scale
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
            rhythm_scale = (
                style.chord_rhythm_scale if style and anchor.event.is_chord else 1.0
            )
            line_baseline = (
                baseline if baseline is not None else _rhythm_line_base(anchor, style)
            ) + (level - 1) * (
                style.rhythm_line_level_step if style else 6.0
            ) * rhythm_scale
            if status == "forward-hook":
                hook_length = (style.beam_hook_length if style else 18.0) * rhythm_scale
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
                hook_length = (style.beam_hook_length if style else 18.0) * rhythm_scale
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
            stroke_width = (
                style.rhythm_line_stroke_width if style else 1.8
            ) * rhythm_scale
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
    if anchor.rhythm_layer is not None:
        rows = pitch_layouts(anchor.event, resolved_style)
        if anchor.rhythm_layer < len(rows):
            row = rows[anchor.rhythm_layer]
            scale = resolved_style.chord_rhythm_scale
            return (
                anchor.y
                + row.note_box.bottom
                + resolved_style.chord_rhythm_line_gap * scale
            )
    return anchor.y + _rhythm_line_offset(anchor.event, resolved_style)


def _rhythm_line_offset(event: Event, style: PublicationStyle) -> float:
    rows = pitch_layouts(event, style)
    note_bottom = max((row.note_box.bottom for row in rows), default=0.0)
    rhythm_scale = style.chord_rhythm_scale if len(event.pitches) > 1 else 1.0
    gap = style.chord_rhythm_line_gap if event.is_chord else style.rhythm_line_gap
    return note_bottom + gap * rhythm_scale


def _is_tuplet(event: Event) -> bool:
    return bool(event.tuplet_id or event.tuplet_count or event.tuplet_spans)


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
    for kind in ("tie", "slur", "slide", "trill"):
        start = bool(getattr(event, f"{kind}_start"))
        stop = bool(getattr(event, f"{kind}_stop"))
        current = getattr(lane_state, kind)
        if stop and current is not None:
            node = _spanner(
                kind,
                current,
                anchor,
                style=style,
                continuation_start=current.continuation_start,
            )
            scene.add(node)
            _register_span_node(scene, node)
            setattr(lane_state, kind, None)
            state.continuations.discard((lane, kind))
        if start:
            setattr(lane_state, kind, anchor)


def _start_spanner_continuations(
    state: _OpenSpanners,
    left: float,
    baseline: float,
    *,
    lane_offsets: dict[LaneKey, float] | None = None,
) -> None:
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
            ),
        )


def _finish_spanners(
    scene: PublicationScene,
    state: _OpenSpanners,
    right: float,
    staff_y: float,
    style: PublicationStyle,
) -> None:
    for lane, lane_state in state.lanes.items():
        for kind in ("tie", "slur", "slide", "trill"):
            current = getattr(lane_state, kind)
            if current is None:
                continue
            end = _Anchor(
                right - 3, current.y, BBox(right - 3, current.y, 1, 1), current.event
            )
            node = _spanner(kind, current, end, style=style, continuation=True)
            scene.add(node)
            _register_span_node(scene, node)
            state.continuations.add((lane, kind))


def _slide_above_reserve(style: PublicationStyle) -> float:
    return max(18.0, style.note_size * 0.55 + style.spanner_base_clearance)


def _spanner(
    kind: str,
    start: _Anchor,
    end: _Anchor,
    style: PublicationStyle | None = None,
    continuation: bool = False,
    continuation_start: bool = False,
    chord_tone: tuple[int, int] | None = None,
) -> SceneNode:
    resolved_style = style or PublicationStyle()
    if (
        kind == "tie"
        and chord_tone is None
        and (start.event.is_chord or end.event.is_chord)
    ):
        first_rows = pitch_layouts(start.event, resolved_style)
        last_rows = pitch_layouts(end.event, resolved_style)
        children = [
            _spanner(
                kind,
                start,
                end,
                resolved_style,
                continuation,
                continuation_start,
                (first_index, last_index),
            )
            for first_index, first in enumerate(first_rows)
            for last_index, last in enumerate(last_rows)
            if (first.pitch.degree, first.pitch.octave, first.pitch.accidental)
            == (last.pitch.degree, last.pitch.octave, last.pitch.accidental)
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
        span = ex - sx
        segment_count = max(1, math.ceil(span / 6.0))
        segment = span / segment_count
        commands = [f"M {sx:g} {base:g}"]
        trill_points = [(sx, base)]
        for index in range(segment_count):
            direction = -1 if index % 2 == 0 else 1
            control = (sx + segment * (index + 0.5), base + direction * 3.0)
            endpoint = (sx + segment * (index + 1), base)
            commands.append(f"q {segment / 2:g} {direction * 3:g} {segment:g} 0")
            trill_points.extend((control, endpoint))
        d = " ".join(commands)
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
        sx, ex = (
            start.x + resolved_style.spanner_endpoint_offset,
            end.x - resolved_style.spanner_endpoint_offset,
        )
        if ex <= sx + 8:
            sx = start.x + 5
            ex = end.x - 5
        span = max(0.0, ex - sx)
        if kind == "slur":
            magnitude = max(
                resolved_style.note_size * 0.45,
                min(resolved_style.note_size * 1.20, span * 0.22),
            )
            height = -magnitude
            base = (
                min(
                    start.y + slur_attachment_top(start.event, resolved_style),
                    end.y + slur_attachment_top(end.event, resolved_style),
                )
                - resolved_style.spanner_base_clearance
            )
        elif chord_tone is not None:
            first = pitch_layouts(start.event, resolved_style)[chord_tone[0]]
            last = pitch_layouts(end.event, resolved_style)[chord_tone[1]]
            base = start.y + first.note_box.top - 2.0
            height = -min(resolved_style.chord_layer_gap * 0.45, span * 0.1)
        else:
            start_bottom = start.y + (
                start.attachment_bottom
                if start.attachment_bottom is not None
                else _event_attachment_bottom(start.event, resolved_style)
            )
            end_bottom = end.y + (
                end.attachment_bottom
                if end.attachment_bottom is not None
                else _event_attachment_bottom(end.event, resolved_style)
            )
            base = max(start_bottom, end_bottom) + resolved_style.tie_below_clearance
            height = max(
                resolved_style.note_size * 0.22,
                min(resolved_style.note_size * 0.45, span * 0.12),
            )
        end_base = end.y + last.note_box.top - 2.0 if chord_tone is not None else base
        control_left = sx + span * 0.33
        control_right = sx + span * 0.67
        endpoint = resolved_style.note_size * 0.025
        midpoint = resolved_style.note_size * 0.06
        # Both ties and slurs are filled, tapered outlines rather than uniform
        # strokes. The signed height also works for upward and downward arches.
        d = (
            f"M {sx:g} {base - endpoint / 2:g} "
            f"C {control_left:g} {base + height - midpoint / 2:g} "
            f"{control_right:g} {end_base + height - midpoint / 2:g} "
            f"{ex:g} {end_base - endpoint / 2:g} "
            f"L {ex:g} {end_base + endpoint / 2:g} "
            f"C {control_right:g} {end_base + height + midpoint / 2:g} "
            f"{control_left:g} {base + height + midpoint / 2:g} "
            f"{sx:g} {base + endpoint / 2:g} Z"
        )
    source_ids = list(
        dict.fromkeys(
            [
                *start.event.source_roles.get(f"{kind}_start", []),
                *end.event.source_roles.get(f"{kind}_stop", []),
            ]
        )
    )
    layout = _spanner_layout(
        kind,
        start,
        end,
        continuation=continuation,
        continuation_start=continuation_start,
        path_points=tuple(trill_points)
        if kind == "trill"
        else tuple(slide_points)
        if kind == "slide"
        else (
            (sx, base),
            (control_left, base + height),
            (control_right, end_base + height),
            (ex, end_base),
        ),
        source_ids=tuple(source_ids),
    )
    attrs: dict[str, str | float | int] = {
        "class": "trill-wavy" if kind == "trill" else kind,
        "d": d,
        **_span_attrs(layout, role=kind),
    }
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
    path_points: tuple[tuple[float, float], ...],
    source_ids: tuple[str, ...],
) -> SpanLayout:
    stroke = 1.8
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
                groups.append(
                    _TupletGroup(
                        span_id,
                        notes,
                        offset + indices[0],
                        offset + indices[-1],
                        notes[0].x - style.tuplet_arc_extend,
                        notes[-1].x + style.tuplet_arc_extend,
                        min(
                            (
                                box.y
                                for anchor in notes
                                for box in anchor.notation_boxes
                            ),
                            default=min(anchor.bbox.y for anchor in notes),
                        ),
                        notes[0].event.tuplet_count or len(notes),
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


def _tuplet_rise(count: int, style: PublicationStyle) -> float:
    _, top, _, bottom = font_registry().ink_bounds(str(count), style.annotation_size)
    return style.tuplet_arc_height + max(0.7, (bottom - top) / 2)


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
        _tuplet_rise(count, style) + max(2.0, style.event_clearance / 2) + 0.7,
    )


def _position_tuplet_layer(
    groups: list[_TupletGroup],
    inner: list[_TupletGroup],
    upper_ink: list[BBox],
    slurs: list[BBox],
    style: PublicationStyle,
) -> None:
    gap = max(2.0, style.event_clearance / 2)
    run: list[_TupletGroup] = []
    low, high, preferred = -math.inf, math.inf, math.inf

    def flush() -> None:
        y = max(low, min(high, preferred))
        for member in run:
            member.y = y
        run.clear()

    for group in groups:
        rise = _tuplet_rise(group.count, style)
        ceiling = group.top - gap - 0.7
        for child in inner:
            if group.left < child.right and child.left < group.right:
                ceiling = min(
                    ceiling,
                    child.y - _tuplet_layer_gap(child.count, style),
                )
        blockers = [
            box
            for box in upper_ink
            if box.x < group.right + 0.7 and group.left - 0.7 < box.x + box.width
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
            above = box.y - gap - 0.7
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
                    ceiling + gap + 0.7 > box.y
                    and ceiling - rise - gap < box.y + box.height
                ):
                    ceiling = box.y - gap - 0.7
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
        center = (first.x + last.x) / 2
        number_width = _text_width(str(count), style.annotation_size)
        gap_half = max(8.0, number_width / 2 + style.tuplet_number_gap)
        source_ids = tuple(
            dict.fromkeys(
                source_id
                for item in group
                for source_id in item.event.source_roles.get("tuplet", [])
            )
        )
        arc_stroke = 1.4
        sx, ex = placement.left, placement.right
        apex_y = y - style.tuplet_arc_height
        span = ex - sx
        gap_half = min(gap_half, span * 0.3)
        left_x = center - gap_half
        right_x = center + gap_half
        left_c1 = sx + (left_x - sx) * 0.35
        left_c2 = sx + (left_x - sx) * 0.85
        right_c1 = right_x + (ex - right_x) * 0.15
        right_c2 = right_x + (ex - right_x) * 0.65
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
                    "d": (
                        f"M {sx:g} {y:g} "
                        f"C {left_c1:g} {apex_y:g} {left_c2:g} {apex_y:g} "
                        f"{left_x:g} {apex_y:g} "
                        f"M {right_x:g} {apex_y:g} "
                        f"C {right_c1:g} {apex_y:g} {right_c2:g} {apex_y:g} "
                        f"{ex:g} {y:g}"
                    ),
                    **_span_attrs(layout, role="tuplet"),
                },
            )
        )
        scene.register_sources(list(layout.source_ids), layout.bbox)
        _ink_left, ink_top, _ink_right, ink_bottom = font_registry().ink_bounds(
            str(count), style.annotation_size
        )
        number_baseline = apex_y - (ink_top + ink_bottom) / 2
        scene.add(
            _text(
                "tuplet-number",
                center,
                number_baseline,
                str(count),
                style.annotation_size,
                anchor="middle",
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
            existing = next(
                (item for item in target if item.source_page_index == page), None
            )
            if existing is None:
                target.append(MeasureRange(page, number, number))
            else:
                if number is not None:
                    existing.start_measure_number = min(
                        existing.start_measure_number or number, number
                    )
                    existing.end_measure_number = max(
                        existing.end_measure_number or number,
                        number + max(1, measure.repeat_count) - 1,
                    )
            break


def _measure_number(value: object) -> int | None:
    text = str(value or "").strip()
    return int(text) if text.isdigit() else None


def _part_name(parts: list[list[JianpuScore]], index: int) -> str:
    return next(
        (score.part_name for score in parts[index] if score.part_name),
        f"声部 {index + 1}",
    )


def _normalized_part_name(name: str) -> str:
    """Normalize common multi-staff suffixes before automatic grouping."""
    normalized = re.sub(r"\s*\(\s*staff\s*\d+\s*\)\s*$", "", name, flags=re.I)
    return re.sub(r"\s+", " ", normalized).strip().casefold()


def _part_groups(parts: list[list[JianpuScore]]) -> list[tuple[int, int]]:
    """Return contiguous groups of staves belonging to the same instrument."""
    count = len(parts)
    if count == 0:
        return []
    groups: list[tuple[int, int]] = []
    start = 0
    previous = _normalized_part_name(_part_name(parts, 0))
    for index in range(1, count):
        current = _normalized_part_name(_part_name(parts, index))
        if current != previous:
            groups.append((start, index))
            start = index
            previous = current
    groups.append((start, count))
    return groups


def _brace_path(x: float, top: float, bottom: float) -> str:
    """Draw a compact left-facing curly brace for one staff group."""
    height = max(20.0, bottom - top)
    middle = top + height / 2
    upper_control = top + height * 0.32
    lower_control = bottom - height * 0.32
    return (
        f"M {x + 8:g} {top:g} "
        f"C {x:g} {top:g} {x:g} {upper_control:g} {x:g} {middle - 7:g} "
        f"C {x - 12:g} {middle - 4:g} {x - 12:g} {middle + 4:g} "
        f"{x:g} {middle + 7:g} "
        f"C {x:g} {lower_control:g} {x:g} {bottom:g} {x + 8:g} {bottom:g}"
    )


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
                    chorded_extension=event.is_chord,
                    pitches=list(event.pitches) if event.is_chord else [],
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


_ACCIDENTAL_RENDER_GLYPH = {"n": "♮"}


def _accidental_text(pitch: JianpuPitch) -> str:
    if pitch.accidental_text:
        return _ACCIDENTAL_RENDER_GLYPH.get(
            pitch.accidental_text, pitch.accidental_text
        )
    value = pitch.accidental
    return {
        Fraction(2): "𝄪",
        Fraction(1): "♯",
        Fraction(1, 2): "↑",
        Fraction(-1, 2): "↓",
        Fraction(-1): "♭",
        Fraction(-2): "𝄫",
    }.get(value, "" if value == 0 else f"{float(value):+g}")


def _text_width(text: str, font_size: float) -> float:
    return font_registry().measure(text, font_size)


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
    attrs: dict[str, str | float | int] | None = None,
    interaction_bbox: BBox | None = None,
) -> SceneNode:
    node_attrs: dict[str, str | float | int] = {
        "class": cls,
        "x": x,
        "y": y,
        "font-size": size,
        "text-anchor": anchor,
    }
    weight = publication_text_weight(cls)
    ink_left, ink_top, ink_right, ink_bottom = font_registry().ink_bounds(
        value, size, weight
    )
    advance = font_registry().measure(value, size, weight)
    offset = (
        -advance * scale_x / 2
        if anchor == "middle"
        else -advance * scale_x
        if anchor == "end"
        else 0.0
    )
    ink = BBox(
        x + offset + ink_left * scale_x,
        y + ink_top * scale_y,
        (ink_right - ink_left) * scale_x,
        (ink_bottom - ink_top) * scale_y,
    )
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
