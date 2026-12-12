"""同一谱行共用横坐标，跨行延音线与连音组在末小节之后结算。"""

from __future__ import annotations

from fractions import Fraction

from ....domain.endings import (
    EndingSpan,
    ending_display_label,
)
from ....domain.voices import (
    LaneKey,
)
from ....models.common.types import MeasureNumberMode
from ....models.score import (
    JianpuScore,
)
from .attributes import _measure_number_baseline
from .barlines import _barline_stroke, _draw_barline
from .draw_measure import _draw_measure
from .layout_types import (
    _BARLINE_THICK_RATIO,
    _STAFF_BRACE_WIDTH,
    _STAFF_BRACKET_CONNECTOR_INSET,
    _STAFF_BRACKET_HOOK_RISE,
    _STAFF_BRACKET_HOOK_WIDTH,
    _Anchor,
    _OpenSpanners,
    _PartLayout,
    _System,
)
from .measure_boxes import _register_measure_box
from .measure_numbers import _flatten_measures
from .page_headers import _bounded_text
from .positions import _shared_cell_positions
from .primitives import _line, _text
from .rhythm_grid import _system_common_shortest_duration
from .scene import BBox, PublicationScene, SceneNode
from .spanners import _finish_spanners, _start_spanner_continuations
from .staff_groups import (
    _bracket_groups,
    _draw_staff_brace,
    _draw_staff_bracket,
    _opening_geometry,
    _staff_brace_offset,
    _staff_bracket_width,
)
from .style import NOTATION_STROKE_SCALE, PublicationStyle
from .tuplets import _draw_system_tuplets


def _draw_system(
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
                cell.measures[part_index] if part_index < len(cell.measures) else None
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
                            "part-name" if len(name.above) == 1 else "part-name-line",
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
                            staff_y + style.event_baseline if not part.lanes else None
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
            note_index = _draw_measure(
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
    _draw_ending_brackets(scene, style, system, y, ending_spans or [])
    _draw_system_tuplets(scene, tuplet_lanes, style, system_node_start)
    return note_index


def _draw_ending_brackets(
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

            add_ending_line("ending-line", line_left, bracket_y, line_right, bracket_y)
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
