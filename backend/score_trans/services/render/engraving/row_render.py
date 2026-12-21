"""跨行推进音符索引和未完成的连线。命中缓存时也必须恢复该行结束后的完整状态。"""

from __future__ import annotations

import copy
from dataclasses import dataclass

from .document_layout import DocumentLayout
from .draw_system import _draw_system
from .incremental import (
    RenderPlanCache,
    RowDraw,
    clone_nodes,
    row_signature,
)
from .layout_types import (
    _OpenSpanners,
    _System,
)
from .scene import PublicationScene


@dataclass(slots=True)
class RowCursor:
    note_index: int
    spanners: list[_OpenSpanners]


def _signature(
    layout: DocumentLayout,
    cursor: RowCursor,
    system: _System,
    draw_y: float,
    page_index: int,
    system_index: int,
) -> str:
    parts = layout.parts
    boundaries = layout.boundaries
    row_cells = tuple(cell.index for cell in system.cells)
    return row_signature(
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
        note_index_in=cursor.note_index,
        spanners=cursor.spanners,
        flags={
            "measure_number_mode": layout.measure_number_mode,
            "first_system_on_page": system_index == 0,
            "show_part_names": page_index == 0 and system_index == 0,
            "playback_tick_offset": layout.playback_tick_offset,
            "part_groups": layout.part_groups,
            "staff_brace_groups": sorted(layout.brace_groups),
        },
        part_profiles=[
            parts[i][0].instrument_profile for i in range(len(parts)) if parts[i]
        ],
        ending_spans=layout.ending_spans_by_part,
        playback_slice=(
            [layout.playback_groups.get(i) for i in row_cells],
            [boundaries[i] for i in row_cells if i < len(boundaries)],
            [cell.source_index for cell in system.cells],
        ),
    )


def render_row(
    scene: PublicationScene,
    layout: DocumentLayout,
    cursor: RowCursor,
    system: _System,
    system_y: float,
    *,
    page_index: int,
    system_index: int,
    plan_cache: RenderPlanCache | None,
    out_cache: RenderPlanCache | None,
) -> str:
    draw_y = system_y + system.top_reserve
    signature = _signature(layout, cursor, system, draw_y, page_index, system_index)
    cached = plan_cache.get(signature) if plan_cache is not None else None
    if cached is not None:
        scene.nodes.extend(clone_nodes(cached.nodes))
        scene.measure_boxes.extend(cached.boxes)
        cursor.note_index = cached.note_index_out
        cursor.spanners = [copy.deepcopy(state) for state in cached.spanners_out]
        return signature

    node_start, box_start = len(scene.nodes), len(scene.measure_boxes)
    cursor.note_index = _draw_system(
        scene,
        layout,
        system,
        draw_y,
        cursor.note_index,
        show_part_names=page_index == 0 and system_index == 0,
        spanners=cursor.spanners,
    )
    if out_cache is not None:
        out_cache.put(
            signature,
            RowDraw(
                nodes=clone_nodes(scene.nodes[node_start:]),
                boxes=list(scene.measure_boxes[box_start:]),
                note_index_out=cursor.note_index,
                spanners_out=[copy.deepcopy(state) for state in cursor.spanners],
            ),
        )

    return signature
