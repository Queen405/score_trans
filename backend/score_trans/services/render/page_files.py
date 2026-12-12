"""将本次写出的 SVG 和映射批量注册。未变更的页面继续引用各自的原文件。"""

from __future__ import annotations

from pathlib import Path

from ...models.common.errors import (
    RenderError,
)
from ...models.provenance.schemas import (
    RenderedTextBlock,
)
from ...models.render.schemas import (
    RenderedSvgPage,
    RenderPageMeasureBox,
    RenderPageMeasureRange,
)
from ...services.files.upload_service import UploadService
from ...services.render import RenderedA4FilePage


def register_pages(
    uploads: UploadService, rendered_pages: list[RenderedA4FilePage]
) -> list[RenderedSvgPage]:
    if not rendered_pages:
        raise RenderError("渲染未生成任何 SVG 页面")
    paths_to_register: list[Path] = []
    for rendered_page in rendered_pages:
        paths_to_register.append(rendered_page.path)
        if rendered_page.render_map_path is not None:
            paths_to_register.append(rendered_page.render_map_path)
    file_ids = uploads.register_many(paths_to_register)
    cursor = 0
    pages: list[RenderedSvgPage] = []
    for index, rendered_page in enumerate(rendered_pages):
        svg_file_id = file_ids[cursor]
        cursor += 1
        render_map_file_id: str | None = None
        if rendered_page.render_map_path is not None:
            render_map_file_id = file_ids[cursor]
            cursor += 1
        pages.append(
            RenderedSvgPage(
                svg_file_id=svg_file_id,
                page_index=index,
                page_width=1240,
                page_height=1754,
                render_map_file_id=render_map_file_id,
                note_index_start=rendered_page.note_index_start,
                note_index_end=rendered_page.note_index_end,
                note_group_start=rendered_page.note_group_start,
                note_group_end=rendered_page.note_group_end,
                playback_start_tick=rendered_page.playback_start_tick,
                playback_end_tick=rendered_page.playback_end_tick,
                layout_key=rendered_page.layout_key,
            )
        )
    return pages


def register_batch_pages(
    uploads: UploadService,
    rendered_pages: list[RenderedA4FilePage],
    page_ocr_texts: dict[int, str],
    measure_ranges_by_page: list[list[RenderPageMeasureRange]],
    rendered_text_blocks: dict[int, list[RenderedTextBlock]] | None = None,
    *,
    page_count: int | None = None,
    changed_indices: list[int] | None = None,
    reused_ids: dict[int, tuple[str, str | None]] | None = None,
    measure_boxes_by_page: list[list] | None = None,
    layout_key: str | None = None,
) -> list[RenderedSvgPage]:
    """Register freshly written pages, keeping the files of unchanged ones.

    ``rendered_pages`` only covers ``changed_indices``; every other page
    reuses the file ids in ``reused_ids`` and skips writing and registering.
    """
    if page_count is None:
        if not rendered_pages:
            raise RenderError("渲染未生成任何 SVG 页面")
        page_count = len(rendered_pages)
        changed_indices = list(range(page_count))
    if not page_count:
        raise RenderError("渲染未生成任何 SVG 页面")
    changed = list(changed_indices or [])
    reused = dict(reused_ids or {})
    by_index = dict(zip(changed, rendered_pages, strict=True))
    # Register every SVG and render-map in one batch: persisting the index
    # per file costs O(files x index size) and dominated the whole render.
    paths_to_register: list[Path] = []
    for index in changed:
        rendered_page = by_index[index]
        paths_to_register.append(rendered_page.path)
        if rendered_page.render_map_path is not None:
            paths_to_register.append(rendered_page.render_map_path)
    file_ids = uploads.register_many(paths_to_register) if paths_to_register else []
    cursor = 0
    pages: list[RenderedSvgPage] = []
    for index in range(page_count):
        if index in reused:
            svg_file_id, render_map_file_id = reused[index]
            rendered_page = None
        else:
            rendered_page = by_index[index]
            svg_file_id = file_ids[cursor]
            cursor += 1
            render_map_file_id = None
            if rendered_page.render_map_path is not None:
                render_map_file_id = file_ids[cursor]
                cursor += 1
        pages.append(
            RenderedSvgPage(
                svg_file_id=svg_file_id,
                page_index=index,
                page_width=1240,
                page_height=1754,
                measure_ranges=measure_ranges_by_page[index]
                if index < len(measure_ranges_by_page)
                else [],
                measure_boxes=[
                    RenderPageMeasureBox(
                        index=box.index,
                        part_index=box.part_index,
                        x=box.x,
                        y=box.y,
                        width=box.width,
                        height=box.height,
                        measure_number=box.measure_number,
                        source_start=box.source_start,
                        source_end=box.source_end,
                        raw_text=box.raw_text,
                        source_page_index=box.source_page_index,
                    )
                    for box in (
                        measure_boxes_by_page[index]
                        if measure_boxes_by_page is not None
                        and index < len(measure_boxes_by_page)
                        else (
                            getattr(rendered_page, "measure_boxes", [])
                            if rendered_page is not None
                            else []
                        )
                    )
                ],
                ocr_text=page_ocr_texts.get(index, ""),
                render_map_file_id=render_map_file_id,
                note_index_start=(
                    rendered_page.note_index_start
                    if rendered_page is not None
                    else None
                ),
                note_index_end=(
                    rendered_page.note_index_end if rendered_page is not None else None
                ),
                note_group_start=(
                    rendered_page.note_group_start
                    if rendered_page is not None
                    else None
                ),
                note_group_end=(
                    rendered_page.note_group_end if rendered_page is not None else None
                ),
                playback_start_tick=(
                    rendered_page.playback_start_tick
                    if rendered_page is not None
                    else None
                ),
                playback_end_tick=(
                    rendered_page.playback_end_tick
                    if rendered_page is not None
                    else None
                ),
                text_blocks=(rendered_text_blocks or {}).get(index, []),
                layout_key=(
                    rendered_page.layout_key
                    if rendered_page is not None
                    else (layout_key or "")
                ),
            )
        )
    return pages
