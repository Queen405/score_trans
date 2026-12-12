"""将排版场景投影为页码、来源小节及正文区间。每个区间相对所属源页计算。"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from ...models.score import JianpuScore
from .engraving.layout_types import MeasureRange, PublicationPage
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


def _public_page(
    page: PublicationPage,
    *,
    parts: list[list[JianpuScore]] | None = None,
) -> RenderedA4Page:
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
    boxes: list[MeasureBox],
    *,
    parts: list[list[JianpuScore]] | None = None,
) -> list[A4MeasureBox]:
    """Convert scene measure boxes into public boxes with source ranges.

    ``MeasureBox.index`` is the flattened measure index *within its part*, so
    resolving the source range needs the same flattening the renderer used.
    Without ``parts`` the geometry is still returned; only the source range is
    left unset, which keeps callers that do not need editing intact.
    """
    flattened: list[list] = []
    if parts is not None:
        flattened = [
            [measure for score in part for measure in score.measures] for part in parts
        ]
    result: list[A4MeasureBox] = []
    for box in boxes:
        measure = None
        if box.part_index < len(flattened):
            part_measures = flattened[box.part_index]
            if 0 <= box.index < len(part_measures):
                measure = part_measures[box.index]
        result.append(
            A4MeasureBox(
                index=box.index,
                part_index=box.part_index,
                x=box.x,
                y=box.y,
                width=box.width,
                height=box.height,
                measure_number=_measure_number(measure),
                source_start=getattr(measure, "source_start_utf16", None),
                source_end=getattr(measure, "source_end_utf16", None),
                raw_text=_measure_raw_text(measure),
                source_page_index=getattr(measure, "source_page_index", None),
            )
        )
    return result


def _measure_number(measure) -> int | None:
    if measure is None:
        return None
    text = str(getattr(measure, "display_number", "") or "").strip()
    return int(text) if text.isdigit() else None


def _measure_raw_text(measure) -> str:
    """Best-effort source text for a measure, reconstructed from its events.

    The A4 path parses from text but does not retain per-measure raw slices, so
    the client derives the exact slice from ``source_start``/``source_end``.
    Returning an empty string keeps the contract honest instead of guessing.
    """
    return ""


def _ranges(ranges: list[MeasureRange]) -> list[A4MeasureRange]:
    return [
        A4MeasureRange(
            item.source_page_index, item.start_measure_number, item.end_measure_number
        )
        for item in ranges
    ]
