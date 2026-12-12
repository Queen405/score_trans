"""在分行之前计算小节显示号、调拍变化与播放顺序。"""

from __future__ import annotations

from fractions import Fraction

from ....domain.playback_timeline import (
    event_onsets,
    measure_boundaries,
    score_onset_groups,
    score_parts,
)
from ....models.score import (
    JianpuScore,
    Measure,
)
from .layout_types import MeasureRange, _Cell


def _normalize_parts(scores: list[JianpuScore]) -> list[list[JianpuScore]]:
    return score_parts(scores)


def _assign_display_measure_numbers(
    parts: list[list[JianpuScore]], initial_measure_number: int
) -> None:
    current = max(1, int(initial_measure_number))
    if len(parts) <= 1:
        for score in parts[0] if parts else []:
            current = _assign_score_measure_numbers(score, current)
        return
    for page_index in range(max(len(part_pages) for part_pages in parts)):
        page_span = 0
        for part_pages in parts:
            if page_index >= len(part_pages):
                continue
            page_span = max(
                page_span,
                sum(
                    max(1, int(getattr(measure, "repeat_count", 1) or 1))
                    for measure in part_pages[page_index].measures
                ),
            )
            _assign_score_measure_numbers(part_pages[page_index], current)
        current += page_span


def _assign_score_measure_numbers(score: JianpuScore, start: int) -> int:
    current = start
    for measure in score.measures:
        measure.display_number = current
        for block in measure.text_blocks:
            if block.role == "measure_number":
                block.text = str(current)
                block.measure_number = current
        current += max(1, int(getattr(measure, "repeat_count", 1) or 1))
    return current


def _flatten_measures(score_pages: list[JianpuScore]) -> list[Measure]:
    return [measure for score in score_pages for measure in score.measures]


def _playback_group_map(cells: list[_Cell]) -> dict[int, dict[Fraction, int]]:
    """Stable original-score onset IDs shared with MIDI source-position markers.

    Repeated performances refer back to these IDs; they do not add SVG groups.
    """
    measures = [cell.measures for cell in cells]
    boundaries = measure_boundaries(measures)
    groups = score_onset_groups(measures)
    return {
        cell.index: {
            start: groups[boundaries[index] + start]
            for measure in cell.measures
            if measure is not None
            for start, event in event_onsets(measure)
            if event.kind == "note" and event.pitches
        }
        for index, cell in enumerate(cells)
    }


def _append_ranges(target: list[MeasureRange], cells: list[_Cell]) -> None:
    for cell in cells:
        for measure in cell.measures:
            if measure is None:
                continue
            page = measure.source_page_index or 0
            number = _measure_number(measure.display_number)
            end = (
                number + max(measure.repeat_count, measure.multi_rest_count) - 1
                if number is not None
                else None
            )
            existing = next(
                (item for item in target if item.source_page_index == page), None
            )
            if existing is None:
                target.append(
                    MeasureRange(
                        page, number, end if measure.multi_rest_count > 1 else number
                    )
                )
            else:
                if number is not None:
                    existing.start_measure_number = min(
                        existing.start_measure_number or number, number
                    )
                    existing.end_measure_number = max(
                        existing.end_measure_number or number,
                        end or number,
                    )
            break


def _measure_number(value: object) -> int | None:
    text = str(value or "").strip()
    return int(text) if text.isdigit() else None
