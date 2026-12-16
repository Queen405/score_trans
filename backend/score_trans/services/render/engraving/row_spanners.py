from __future__ import annotations
from .layout_types import (
    _OpenSpanners,
)
from .measure_boxes import _register_measure_box
from .measure_frame import MeasureFrame
from .scene import PublicationScene
from .spanners import _finish_spanners, _start_spanner_continuations
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .draw_system import _RowDrawing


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


def _open_spanners(row: _RowDrawing, x0: float, spanners: list[_OpenSpanners]) -> None:
    system, style, y = row.system, row.layout.style, row.y
    for part_index, state in enumerate(spanners):
        staff_y = y + system.parts[part_index].offset
        _start_spanner_continuations(
            state,
            x0,
            staff_y + style.event_baseline,
            lane_offsets=system.parts[part_index].lanes,
            slur_left=row.slur_left(part_index, x0),
        )


def _close_spanners(row: _RowDrawing, x: float, spanners: list[_OpenSpanners]) -> None:
    scene, system, style, y = row.scene, row.system, row.layout.style, row.y
    playback_boundaries = row.layout.boundaries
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
