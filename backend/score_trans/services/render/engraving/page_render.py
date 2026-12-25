"""一个页面独占场景和来源区间。跨页只传递行游标，页面缓存由本轮渲染会话管理。"""

from __future__ import annotations

from dataclasses import dataclass

from ....config.settings import MIDI_TICKS_PER_BEAT
from ....domain.playback.playback_timeline import to_tick
from .continuation_headers import _PageChromeOptions, _page_chrome
from .document_layout import DocumentLayout
from .incremental import (
    RenderPlanCache,
    page_signature,
)
from .layout_types import (
    MeasureRange,
    PublicationPage,
    _System,
)
from .measure_numbers import _append_ranges
from .pagination import (
    _page_layout_features,
    _page_system_positions,
    _page_system_top,
    _pagination_limits,
)
from .qa import check_scene_geometry
from .row_render import RowCursor, render_row
from .scene import PublicationScene
from .svg_backend import scene_to_svg


@dataclass(frozen=True, slots=True, kw_only=True)
class PageRenderer:
    layout: DocumentLayout
    coordinate_scale: float
    layout_key: str
    page_index_offset: int
    show_page_number: bool
    verify_geometry: bool
    fit_content_height: bool
    plan_cache: RenderPlanCache | None
    out_cache: RenderPlanCache | None

    def _new_scene(
        self, page_index: int, page_systems: list[_System]
    ) -> PublicationScene:
        style = self.layout.style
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
                    style, first_page=page_index == 0 and self.layout.first_header
                )
                scene.layout_header_gap = (
                    first_system_top - style.header_system_gap,
                    first_system_top,
                )
            scene.layout_features = _page_layout_features(
                page_systems, fixed_layout=bool(style.measures_per_system)
            )
            if self.layout.fit_scale < 0.9:
                scene.layout_features += ("reduced-score",)
        _page_chrome(
            scene,
            style,
            self.layout.headers,
            page_index + self.page_index_offset,
            _PageChromeOptions(self.show_page_number, page_systems),
        )

        return scene

    def _playback(
        self, scene: PublicationScene, page_systems: list[_System]
    ) -> list[int]:
        layout = self.layout
        page_cells = [cell for system in page_systems for cell in system.cells]
        if page_cells:
            scene.playback_start_tick = layout.playback_tick_offset + to_tick(
                layout.boundaries[page_cells[0].index], MIDI_TICKS_PER_BEAT
            )
            scene.playback_end_tick = layout.playback_tick_offset + to_tick(
                layout.boundaries[page_cells[-1].index + 1], MIDI_TICKS_PER_BEAT
            )
        scene.playback_ppq = MIDI_TICKS_PER_BEAT
        return [
            group
            for cell in page_cells
            for group in layout.playback_groups.get(cell.index, {}).values()
        ]

    def _svg(
        self, scene: PublicationScene, page_index: int, page_row_signatures: list[str]
    ) -> str:
        style = self.layout.style
        if self.verify_geometry:
            check_scene_geometry(scene, style)
        page_key = page_signature(
            parts=(
                page_index + self.page_index_offset,
                len(self.layout.pages),
                self.layout.headers,
                self.show_page_number,
                style.page_width,
                style.page_height,
                tuple(page_row_signatures),
            )
        )
        page_svg = (
            self.plan_cache.get_page_svg(page_key)
            if self.plan_cache is not None
            else None
        )
        if page_svg is None:
            page_svg = scene_to_svg(scene, style)
            if self.out_cache is not None:
                self.out_cache.put_page_svg(page_key, page_svg)

        return page_svg

    def _origins(self, page_index: int) -> list[float]:
        layout = self.layout
        if layout.page_origins is not None:
            return layout.page_origins[page_index]
        return _page_system_positions(
            layout.pages[page_index],
            layout.style,
            page_index=page_index,
            page_count=len(layout.pages),
            show_title=layout.first_header,
            fixed_pitch=layout.fixed_pitch,
            fit_content_height=self.fit_content_height,
        )[0]

    def render(self, page_index: int, cursor: RowCursor) -> PublicationPage:
        layout = self.layout
        page_systems = layout.pages[page_index]
        scene = self._new_scene(page_index, page_systems)
        page_groups = self._playback(scene, page_systems)
        note_start = cursor.note_index
        system_origins = self._origins(page_index)
        page_ranges: list[MeasureRange] = []
        signatures = []
        for index, (system, y) in enumerate(
            zip(page_systems, system_origins, strict=True)
        ):
            signatures.append(
                render_row(
                    scene,
                    layout,
                    cursor,
                    system,
                    y,
                    page_index=page_index,
                    system_index=index,
                    plan_cache=self.plan_cache,
                    out_cache=self.out_cache,
                )
            )
            _append_ranges(page_ranges, system.cells)
        if cursor.note_index > note_start:
            scene.note_index_start = note_start
            scene.note_index_end = cursor.note_index - 1
        page_svg = self._svg(scene, page_index, signatures)
        return PublicationPage(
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
