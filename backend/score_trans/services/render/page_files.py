"""按整谱页序拼回已注册文件。保存时只写变化页，坐标和附件始终取自本次排版。"""

from __future__ import annotations

from pathlib import Path

from ...models.common.errors import RenderError
from ...models.provenance.schemas import RenderedTextBlock
from ...models.render.schemas import (
    RenderedSvgPage,
    RenderPageMeasureBox,
    RenderPageMeasureRange,
)
from ..files.upload_service import UploadService
from .publication_pages import (
    A4_PAGE_HEIGHT,
    A4_PAGE_WIDTH,
    RenderedA4FilePage,
    RenderedA4Page,
)

PageIds = tuple[str, str | None]


def _register_files(
    uploads: UploadService, pairs: list[tuple[Path, Path | None]]
) -> list[PageIds]:
    """一次更新索引，严格按每页的 SVG、来源映射顺序取回 ID。"""
    paths = [path for pair in pairs for path in pair if path is not None]
    if not paths:
        return []
    ids = iter(uploads.register_many(paths))
    return [
        (next(ids), next(ids) if mapping is not None else None) for _, mapping in pairs
    ]


def _registered_page(
    index: int,
    ids: PageIds,
    page: RenderedA4FilePage | RenderedA4Page,
    *,
    reused: bool = False,
) -> RenderedSvgPage:
    # 缓存命中沿用已写出的定位文件，不在回执中另行补写播放区间。
    return RenderedSvgPage(
        page_index=index,
        svg_file_id=ids[0],
        render_map_file_id=ids[1],
        page_width=A4_PAGE_WIDTH,
        page_height=A4_PAGE_HEIGHT,
        layout_key=page.layout_key,
        note_index_start=None if reused else page.note_index_start,
        note_index_end=None if reused else page.note_index_end,
        note_group_start=None if reused else page.note_group_start,
        note_group_end=None if reused else page.note_group_end,
        playback_start_tick=None if reused else page.playback_start_tick,
        playback_end_tick=None if reused else page.playback_end_tick,
    )


def register_pages(
    uploads: UploadService, rendered_pages: list[RenderedA4FilePage]
) -> list[RenderedSvgPage]:
    if not rendered_pages:
        raise RenderError("渲染未生成任何 SVG 页面")
    ids = _register_files(
        uploads, [(p.path, p.render_map_path) for p in rendered_pages]
    )
    return [_registered_page(i, ids[i], page) for i, page in enumerate(rendered_pages)]


def register_batch_pages(
    uploads: UploadService,
    pages: list[RenderedA4Page],
    changed: dict[int, Path],
    reused: dict[int, PageIds],
    page_ocr_texts: dict[int, str],
    measure_ranges_by_page: list[list[RenderPageMeasureRange]],
    rendered_text_blocks: dict[int, list[RenderedTextBlock]],
) -> list[RenderedSvgPage]:
    if not pages:
        raise RenderError("渲染未生成任何 SVG 页面")
    registered = _register_files(
        uploads,
        [(path, path.with_suffix(".render-map.json")) for path in changed.values()],
    )
    ids = {**reused, **dict(zip(changed, registered, strict=True))}
    result = []
    for i, page in enumerate(pages):
        entry = _registered_page(i, ids[i], page, reused=i in reused)
        entry.measure_ranges = measure_ranges_by_page[i]
        entry.measure_boxes = [
            RenderPageMeasureBox.model_validate(box, from_attributes=True)
            for box in page.measure_boxes
        ]
        entry.ocr_text = page_ocr_texts.get(i, "")
        entry.text_blocks = rendered_text_blocks.get(i, [])
        result.append(entry)
    return result
