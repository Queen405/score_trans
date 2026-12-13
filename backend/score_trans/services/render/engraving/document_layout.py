"""计算整谱的编号、分行、分页和播放坐标。页面绘制只读取结果，不推进文档状态。"""

from __future__ import annotations

from dataclasses import dataclass, replace
from fractions import Fraction

from ....domain.endings import (
    MAX_NOTATION_ENDING_MEASURES,
    EndingSpan,
    ending_spans,
)
from ....domain.playback_timeline import (
    measure_boundaries,
    score_parts,
)
from ....domain.voices import split_staff_name
from ....models.common.errors import SystemHeightError
from ....models.common.types import MeasureNumberMode
from ....models.score import (
    JianpuScore,
    Measure,
)
from .cells import _build_cells, _document_chord_layer_style
from .incremental import RenderPlanCache
from .layout_types import (
    _PageHeaders,
    _System,
)
from .line_breaks import _break_systems
from .measure_numbers import (
    _assign_display_measure_numbers,
    _flatten_measures,
    _playback_group_map,
)
from .page_headers import _plan_page_headers
from .pagination import (
    _fixed_systems_height,
    _minimum_system_pitch,
    _paginate,
    _pagination_bottom,
    _solve_fixed_pagination,
)
from .staff_groups import _part_groups, _part_name, _staff_brace_groups
from .style import PublicationStyle


@dataclass(frozen=True, slots=True)
class DocumentLayout:
    style: PublicationStyle
    headers: _PageHeaders
    pages: list[list[_System]]
    fixed_pitch: float | None
    first_header: bool
    parts: list[list[JianpuScore]]
    measures: list[list[Measure]]
    part_groups: list[tuple[int, int]]
    brace_groups: set[tuple[int, int]]
    ending_spans_by_part: list[list[EndingSpan]]
    playback_groups: dict[int, dict[Fraction, int]]
    boundaries: list[Fraction]
    playback_tick_offset: int
    measure_number_mode: MeasureNumberMode


def _page_layout(
    systems: list[_System],
    style: PublicationStyle,
    *,
    first_header: bool,
    original_header_height: float,
    fit_content_height: bool,
) -> tuple[PublicationStyle, float | None, list[list[_System]]]:
    fixed_layout = bool(style.measures_per_system)
    if systems and first_header and not fit_content_height:
        first_system = systems[0]
        first_height = (
            _fixed_systems_height([first_system], style, _minimum_system_pitch(style))
            if fixed_layout
            else first_system.height
        )
        if (
            style.first_system_header_height > original_header_height + 1e-6
            and style.margin_top + style.first_system_header_height + first_height
            > _pagination_bottom(style) + 1e-6
        ):
            raise SystemHeightError(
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

    return style, fixed_pitch, pages or [[]]


def plan_document(
    scores: list[JianpuScore],
    style: PublicationStyle,
    *,
    initial_measure_number: int | None,
    title: str | None,
    show_title: bool,
    page_index_offset: int,
    playback_group_offset: int,
    playback_tick_offset: int,
    measure_number_mode: MeasureNumberMode,
    fit_content_height: bool,
    cache: RenderPlanCache | None,
) -> DocumentLayout:
    parts = score_parts(scores)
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
        spacing_cache=cache,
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
    part_names = _visible_names(parts, brace_groups)
    ending_spans_by_part = [
        ending_spans(
            [
                cell.measures[part_index] if part_index < len(cell.measures) else None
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
        brace_groups=tuple(sorted(brace_groups)),
        part_names=part_names,
        ending_spans_by_part=ending_spans_by_part,
        reserve_number_space=measure_number_mode != "none",
        layout_cache=cache,
    )

    style, fixed_pitch, pages = _page_layout(
        systems,
        style,
        first_header=first_header,
        original_header_height=original_header_height,
        fit_content_height=fit_content_height,
    )
    return DocumentLayout(
        style=style,
        headers=headers,
        pages=pages,
        fixed_pitch=fixed_pitch,
        first_header=first_header,
        parts=parts,
        measures=[_flatten_measures(part) for part in parts],
        part_groups=part_groups,
        brace_groups=brace_groups,
        ending_spans_by_part=ending_spans_by_part,
        playback_groups=playback_groups,
        boundaries=boundaries,
        playback_tick_offset=playback_tick_offset,
        measure_number_mode=measure_number_mode,
    )


def _visible_names(
    parts: list[list[JianpuScore]], brace_groups: set[tuple[int, int]]
) -> dict[int, str]:
    part_count = len(parts)
    part_names = {
        start: split_staff_name(_part_name(parts, start))[0].strip()
        for start in range(part_count)
        if (part_count > 1 or any(score.part_name for score in parts[start]))
        and not any(a < start < b for a, b in brace_groups)
    }
    return part_names
