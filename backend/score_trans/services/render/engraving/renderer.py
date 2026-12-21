"""组织整曲排版与增量绘制。跨页状态只在此处按阅读顺序推进。"""

from __future__ import annotations

from dataclasses import replace

from ....models.common.types import MeasureNumberMode
from ....models.render.layout import PUBLICATION_ENGINE_VERSION
from ....domain.sources.provenance import slot_sources
from ....models.score import Event, JianpuScore
from .document_layout import plan_document
from .incremental import RenderPlanCache
from .layout_types import PublicationPage, _OpenSpanners
from .page_render import PageRenderer
from .row_render import RowCursor
from .style import PublicationStyle


def _zheng_events(events: list[Event]) -> list[Event]:
    """扫摇的双弧和交替折线共享起音的定位，遇休止或小节线结束。"""
    result = []
    groups: dict[tuple[str | None, str | None], tuple[int, tuple[str, ...]]] = {}
    mark = "guzheng-sweep-tremolo"
    for event in events:
        item = replace(event, guzheng_slides=True)
        key = (event.staff, event.voice)
        if event.kind != "note":
            groups.pop(key, None)
        elif mark in event.technical:
            sources = tuple(
                slot_sources(event, "technical", mark, event.technical.index(mark))
            )
            groups[key] = (1, sources)
        elif key in groups:
            step, sources = groups.pop(key)
            if step < 3:
                groups[key] = (step + 1, sources)
            item.technical = [*event.technical, mark]
            item.sweep_step = step
            item.sweep_sources = sources
        result.append(item)
    return result


def _with_zheng_profile(score: JianpuScore) -> JianpuScore:
    """为排版副本设置古筝滑音方向和扫摇分组，避免修改共享的解析结果。"""
    if score.instrument_profile != "guzheng":
        return score
    measures = [replace(m, events=_zheng_events(m.events)) for m in score.measures]
    return replace(score, measures=measures)


class PublicationRenderer:
    """每次请求创建独立的排版和绘制状态。调用者可以显式传入、收集增量缓存。"""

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
        layout = plan_document(
            [_with_zheng_profile(score) for score in scores],
            self._style_for_page(page_width, page_height),
            title=title,
            show_title=show_title,
            page_index_offset=page_index_offset,
            initial_measure_number=initial_measure_number,
            measure_number_mode=measure_number_mode,
            playback_group_offset=playback_group_offset,
            playback_tick_offset=playback_tick_offset,
            fit_content_height=fit_content_height,
            cache=plan_cache if plan_cache is not None else out_cache,
        )
        pages = PageRenderer(
            layout=layout,
            coordinate_scale=self.coordinate_scale * layout.fit_scale,
            layout_key=self.layout_key,
            page_index_offset=page_index_offset,
            show_page_number=show_page_number,
            verify_geometry=verify_geometry,
            fit_content_height=fit_content_height,
            plan_cache=plan_cache,
            out_cache=out_cache,
        )
        cursor = RowCursor(0, [_OpenSpanners() for _ in layout.parts])
        return [pages.render(index, cursor) for index in range(len(layout.pages))]

    def _style_for_page(
        self, page_width: float | None, page_height: float | None
    ) -> PublicationStyle:
        if page_width is None and page_height is None:
            return self.style

        return replace(
            self.style,
            page_width=max(1.0, float(page_width or self.style.page_width)),
            page_height=max(1.0, float(page_height or self.style.page_height)),
        )
