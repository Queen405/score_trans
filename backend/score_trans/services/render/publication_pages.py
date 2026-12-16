"""将排版场景投影为页码、来源小节及正文区间。每个区间相对所属源页计算。"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from ...domain.playback.playback_timeline import score_parts
from ...models.score import JianpuScore, Measure
from .engraving.layout_types import MeasureRange, PublicationPage
from .engraving.measure_numbers import _flatten_measures, measure_number_as_int
from .engraving.scene import MeasureBox

A4_PAGE_WIDTH = 1240
A4_PAGE_HEIGHT = 1754


@dataclass(slots=True)
class A4MeasureRange:
    source_page_index: int
    start_measure_number: int | None
    end_measure_number: int | None


@dataclass(slots=True)
class A4MeasureBox:
    """A measure's clickable rectangle plus its page-body source range."""

    index: int
    part_index: int
    x: float
    y: float
    width: float
    height: float
    measure_number: int | None = None
    source_start: int | None = None
    source_end: int | None = None
    raw_text: str = ""
    source_page_index: int | None = None


@dataclass(slots=True)
class RenderedA4Page:
    svg: str
    measure_ranges: list[A4MeasureRange]
    measure_boxes: list[A4MeasureBox] = field(default_factory=list)
    note_index_start: int | None = None
    note_index_end: int | None = None
    note_group_start: int | None = None
    note_group_end: int | None = None
    playback_start_tick: int | None = None
    playback_end_tick: int | None = None
    layout_key: str = ""


@dataclass(slots=True)
class RenderedA4FilePage:
    path: Path
    measure_ranges: list[A4MeasureRange]
    measure_boxes: list[A4MeasureBox] = field(default_factory=list)
    note_index_start: int | None = None
    note_index_end: int | None = None
    note_group_start: int | None = None
    note_group_end: int | None = None
    playback_start_tick: int | None = None
    playback_end_tick: int | None = None
    render_map_path: Path | None = None
    layout_key: str = ""


def part_measures(scores: list[JianpuScore]) -> list[list[Measure]]:
    """小节序号在每个分谱内从零开始。全曲只展开一次，供各页命中框查询。"""
    return [_flatten_measures(part) for part in score_parts(scores)]


def _public_page(page: PublicationPage, parts: list[list[Measure]]) -> RenderedA4Page:
    return RenderedA4Page(
        svg=page.svg,
        measure_ranges=_ranges(page.measure_ranges),
        measure_boxes=_measure_boxes(page.scene.measure_boxes, parts=parts),
        note_index_start=page.note_index_start,
        note_index_end=page.note_index_end,
        note_group_start=page.note_group_start,
        note_group_end=page.note_group_end,
        playback_start_tick=page.playback_start_tick,
        playback_end_tick=page.playback_end_tick,
        layout_key=page.scene.layout_key,
    )


def _measure_boxes(
    boxes: list[MeasureBox], *, parts: list[list[Measure]]
) -> list[A4MeasureBox]:
    result: list[A4MeasureBox] = []
    for box in boxes:
        measure = None
        if 0 <= box.part_index < len(parts) and 0 <= box.index < len(
            parts[box.part_index]
        ):
            measure = parts[box.part_index][box.index]
        result.append(
            A4MeasureBox(
                index=box.index,
                part_index=box.part_index,
                x=box.x,
                y=box.y,
                width=box.width,
                height=box.height,
                measure_number=measure_number_as_int(measure.display_number)
                if measure is not None
                else None,
                source_start=getattr(measure, "source_start_utf16", None),
                source_end=getattr(measure, "source_end_utf16", None),
                source_page_index=getattr(measure, "source_page_index", None),
            )
        )
    return result


def _ranges(ranges: list[MeasureRange]) -> list[A4MeasureRange]:
    return [
        A4MeasureRange(
            item.source_page_index, item.start_measure_number, item.end_measure_number
        )
        for item in ranges
    ]
