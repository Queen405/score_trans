"""按排版顺序写出 SVG 和定位数据。写文件使用的页码与屏幕页码保持一致。"""

from __future__ import annotations

import json
from pathlib import Path

from ...domain.playback_timeline import score_parts
from ...models.common.types import MeasureNumberMode
from ...models.score import JianpuScore
from .engraving.layout_types import PublicationPage
from .main import (
    render_scores_page_svg,
)
from .options import RenderOptions
from .publication_pages import RenderedA4FilePage, _measure_boxes, _ranges


def write_pages(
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


def write_rendered_a4_pages_to_files(
    pages: list[PublicationPage],
    scores: list[JianpuScore],
    output_path: Path,
) -> list[RenderedA4FilePage]:
    """只写已经完成排版的页面。以同一批场景生成 SVG 和定位框，避免两次分页结果不一致。"""
    paths = write_pages(pages, output_path)
    parts = score_parts(scores) if scores else []
    return [
        RenderedA4FilePage(
            path=path,
            measure_ranges=_ranges(page.measure_ranges),
            measure_boxes=_measure_boxes(page.scene.measure_boxes, parts=parts),
            note_index_start=page.note_index_start,
            note_index_end=page.note_index_end,
            note_group_start=page.note_group_start,
            note_group_end=page.note_group_end,
            playback_start_tick=page.playback_start_tick,
            playback_end_tick=page.playback_end_tick,
            render_map_path=path.with_suffix(".render-map.json"),
            layout_key=page.scene.layout_key,
        )
        for page, path in zip(pages, paths, strict=True)
    ]


def render_scores_page_file_to_svg(
    scores: list[JianpuScore],
    output_path: Path,
    *,
    page_width: float,
    page_height: float,
    title: str | None = None,
    measure_number_mode: MeasureNumberMode = "all",
    initial_measure_number: int | None = 1,
) -> Path:
    """多声部版本，与 render_score_page_file_to_svg 对应。"""
    first = scores[0] if scores else JianpuScore()
    svg = render_scores_page_svg(
        scores,
        page_width=page_width,
        page_height=page_height,
        options=RenderOptions(
            title=title or first.title,
            measure_number_mode=measure_number_mode,
            initial_measure_number=initial_measure_number,
        ),
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(svg, encoding="utf-8")
    return output_path
