"""同一谱行共用横坐标，跨行延音线与连音组在末小节之后结算。"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

from ....domain.score.voices import LaneKey
from ....models.score import Measure
from .attributes import _measure_number_baseline
from .barlines import _draw_barline
from .document_layout import DocumentLayout
from .draw_measure import NoteGrid, _draw_measure
from .ending_brackets import _draw_ending_brackets
from .fonts import font_registry
from .layout_types import (
    _Anchor,
    _Cell,
    _OpenSpanners,
    _PartLayout,
    _System,
)
from .measure_boxes import _register_measure_box
from .measure_frame import BarPlan, MeasureFrame, MeasureLabels, TupletLanes
from .positions import _shared_cell_positions
from .range_ink import RowRanges
from .rhythm_grid import _system_common_shortest_duration
from .scene import PublicationScene
from .spanners import _finish_spanners, _start_spanner_continuations
from .system_opening import _draw_opening, _draw_part_name, _Opening
from .tuplets import _draw_system_tuplets


def _bar_plan(
    system: _System,
    opening: _Opening,
    cell_index: int,
    part_index: int,
    measure: Measure,
    all_measures: list[Measure],
) -> BarPlan:
    """小节线按原谱相邻小节归属。反复起点即使跨行也只画一次。"""
    row_end = cell_index == len(system.cells) - 1
    part = system.parts[part_index]
    cell = system.cells[cell_index]
    previous_measure = (
        system.cells[cell_index - 1].measures[part_index] if cell_index else None
    )
    next_measure = (
        system.cells[cell_index + 1].measures[part_index] if not row_end else None
    )

    following = cell.source_index + measure.multi_rest_count
    return BarPlan(
        start_repeat_joined=previous_measure is not None
        and previous_measure.repeat_end,
        joined_repeat_start=next_measure
        if measure.repeat_end and next_measure is not None and next_measure.repeat_start
        else None,
        repeat_start_x=opening.repeat_x if cell_index == 0 else None,
        draw_terminal=following == len(all_measures),
        draw_end_bar=measure.repeat_end
        or measure.section_end
        or following >= len(all_measures)
        or not all_measures[following].repeat_start,
        end_bar_sections=part.end_bar_sections if row_end else (),
    )


def _record_measure(
    scene: PublicationScene,
    frame: MeasureFrame,
    part_index: int,
    source_index: int,
    node_start: int,
) -> None:
    """命中框只覆盖该小节本次新增的节点。多小节休止不能作为单小节编辑。"""
    if frame.measure.absent_part:
        return
    measure_nodes = scene.nodes[node_start:]
    for node in measure_nodes:
        node.measure_key = f"{part_index}:{source_index}"
    if frame.measure.multi_rest_count == 1:
        _register_measure_box(
            scene,
            index=source_index,
            part_index=part_index,
            x=frame.x,
            width=frame.width,
            bar_top=frame.y + frame.part_layout.bar_top,
            bar_bottom=frame.y + frame.part_layout.bar_bottom,
            nodes=measure_nodes,
            measure=frame.measure,
        )


@dataclass(frozen=True, slots=True)
class _RowDrawing:
    scene: PublicationScene
    layout: DocumentLayout
    system: _System
    y: float
    opening: _Opening
    show_part_names: bool
    common_shortest: Fraction | None
    ranges: list[RowRanges]

    def draw_cell(
        self,
        cell_index: int,
        x: float,
        width: float,
        note_index: int,
        spanners: list[_OpenSpanners],
        tuplet_lanes: TupletLanes,
    ) -> int:
        scene, system, style = self.scene, self.system, self.layout.style
        cell = system.cells[cell_index]
        common_shortest = self.common_shortest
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

        for part_index, part in enumerate(system.parts):
            staff_y = self.y + part.offset
            if self.show_part_names and cell_index == 0:
                _draw_part_name(
                    scene,
                    style,
                    part,
                    x,
                    self.label_y(part_index, staff_y),
                    self.opening.label_edges[part_index],
                )
            measure = (
                cell.measures[part_index] if part_index < len(cell.measures) else None
            )
            if measure is None:
                self.draw_empty_part(part, staff_y, x + width)
                continue
            frame = MeasureFrame(style, measure, x, staff_y, width, part)
            node_start = len(scene.nodes)
            note_index = _draw_measure(
                scene,
                frame,
                self.labels(cell_index, part_index, x),
                _bar_plan(
                    system,
                    self.opening,
                    cell_index,
                    part_index,
                    measure,
                    self.layout.measures[part_index],
                ),
                self.grid(cell, part_index, shared_positions),
                note_index,
                spanners[part_index],
                tuplet_lanes,
            )
            _record_measure(scene, frame, part_index, cell.source_index, node_start)
        return note_index

    def label_y(self, index: int, y: float) -> float:
        first = self.system.parts[index]
        if first.name and not first.name.above:
            for start, end in self.layout.brace_groups:
                if index == start:
                    last = self.system.parts[end - 1]
                    center = (
                        y + first.bar_top + self.y + last.offset + last.bar_bottom
                    ) / 2
                    return center - first.bar_top - first.name.size * 0.43
        return y

    def draw_empty_part(self, part: _PartLayout, staff_y: float, right: float) -> None:
        scene, style = self.scene, self.layout.style
        for top, bottom in part.end_bar_sections or ((part.bar_top, part.bar_bottom),):
            _draw_barline(
                scene,
                right,
                staff_y + top,
                staff_y + bottom,
                style,
                kind="normal",
                note_baseline=(
                    staff_y + style.event_baseline if not part.lanes else None
                ),
            )

    def labels(self, cell_index: int, part_index: int, x: float) -> MeasureLabels:
        part = self.system.parts[part_index]
        cell = self.system.cells[cell_index]
        return MeasureLabels(
            draw_number=part_index == 0
            and (
                self.layout.measure_number_mode == "all"
                or (self.layout.measure_number_mode == "row_start" and cell_index == 0)
            ),
            number_x=self.opening.connector_x
            if cell_index == 0 and self.opening.connected
            else x,
            number_baseline=part.repeat_number_baselines.get(
                cell.index, _measure_number_baseline(self.layout.style)
            ),
            attributes=part.attributes.get(cell.index, ()),
            draw_tempo=part_index == 0 and cell.tempo_change,
        )

    def slur_left(self, part_index: int, x: float) -> float:
        labels = self.labels(0, part_index, x)
        measure = self.system.cells[0].measures[part_index]
        if not labels.draw_number or measure is None:
            return x + 3
        style = self.layout.style
        left, _, right, _ = font_registry().ink_bounds(
            str(measure.display_number),
            style.measure_number_size,
            style.score_label_weight,
        )
        return max(x + 3, labels.number_x + (right - left) / 2 + style.event_clearance)

    def grid(
        self, cell: _Cell, part_index: int, positions: dict[Fraction, float] | None
    ) -> NoteGrid:
        return NoteGrid(
            ranges=self.ranges[part_index],
            part_index=part_index,
            shared_positions=positions,
            note_groups=self.layout.playback_groups.get(cell.index),
            playback_start=self.layout.boundaries[cell.index],
            playback_tick_offset=self.layout.playback_tick_offset,
            pitch_overrides=self.system.parts[part_index].pitch_overrides.get(
                cell.index
            ),
            instrument_profile=self.layout.parts[part_index][0].instrument_profile,
            common_shortest=self.common_shortest,
        )


def _draw_system(
    scene: PublicationScene,
    layout: DocumentLayout,
    system: _System,
    y: float,
    note_index: int,
    *,
    show_part_names: bool,
    spanners: list[_OpenSpanners],
) -> int:
    style = layout.style
    playback_boundaries = layout.boundaries
    x0 = style.margin_left

    opening = _draw_opening(
        scene, style, system, y, layout.part_groups, layout.brace_groups
    )
    x = x0
    system_node_start = len(scene.nodes)
    common_shortest = _system_common_shortest_duration(system.cells)
    row = _RowDrawing(
        scene,
        layout,
        system,
        y,
        opening,
        show_part_names,
        common_shortest,
        [RowRanges() for _ in system.parts],
    )
    for part_index, state in enumerate(spanners):
        staff_y = y + system.parts[part_index].offset
        _start_spanner_continuations(
            state,
            x0,
            staff_y + style.event_baseline,
            lane_offsets=system.parts[part_index].lanes,
            slur_left=row.slur_left(part_index, x0),
        )
    tuplet_lanes: dict[tuple[int, LaneKey | None], list[list[_Anchor]]] = {}

    for cell_index, (_cell, width) in enumerate(
        zip(system.cells, system.widths, strict=True)
    ):
        note_index = row.draw_cell(
            cell_index, x, width, note_index, spanners, tuplet_lanes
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
    for ranges in row.ranges:
        ranges.draw(scene)
    _draw_ending_brackets(scene, style, system, y, layout.ending_spans_by_part)
    _draw_system_tuplets(scene, tuplet_lanes, style, system_node_start)
    return note_index
