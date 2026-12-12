"""组织整曲排版与增量绘制。跨页状态只在此处按阅读顺序推进。"""

from __future__ import annotations

import copy
import json
from dataclasses import replace
from pathlib import Path

from ....config.settings import MIDI_TICKS_PER_BEAT
from ....domain.endings import (
    MAX_NOTATION_ENDING_MEASURES,
    ending_spans,
)
from ....domain.playback_timeline import (
    measure_boundaries,
    to_tick,
)
from ....domain.voices import (
    split_staff_name,
)
from ....models.common.errors import RenderError
from ....models.common.types import MeasureNumberMode
from ....models.render.layout import PUBLICATION_ENGINE_VERSION
from ....models.score import (
    JianpuScore,
)
from .cells import _build_cells, _document_chord_layer_style
from .draw_system import _draw_system
from .incremental import (
    RenderPlanCache,
    RowDraw,
    clone_nodes,
    page_signature,
    row_signature,
)
from .layout_types import MeasureRange, PublicationPage, _OpenSpanners
from .line_breaks import _break_systems
from .measure_numbers import (
    _append_ranges,
    _assign_display_measure_numbers,
    _normalize_parts,
    _playback_group_map,
)
from .page_headers import _page_chrome, _plan_page_headers
from .pagination import (
    _fixed_systems_height,
    _minimum_system_pitch,
    _page_layout_features,
    _page_system_positions,
    _page_system_top,
    _paginate,
    _pagination_bottom,
    _pagination_limits,
    _solve_fixed_pagination,
)
from .qa import check_scene_geometry
from .scene import PublicationScene
from .staff_groups import _part_groups, _part_name, _staff_brace_groups
from .style import PublicationStyle
from .svg_backend import scene_to_svg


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
                    next_note_index = _draw_system(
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
