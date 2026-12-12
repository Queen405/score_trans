"""同一时间位置的分谱必须共同折叠多小节休止，换页换行处保留源小节。"""

from __future__ import annotations

from dataclasses import replace

from ....models.score import Measure
from .layout_types import _Cell


def _can_collapse(track: list[Measure], index: int, count: int) -> bool:
    if index + count > len(track):
        return False
    first = track[index]
    if first.multi_rest_count != count:
        return False
    return not any(
        m.new_system or m.new_page or m.source_page_index != first.source_page_index
        for m in track[index + 1 : index + count]
    )


def _column(
    tracks: list[list[Measure]], index: int
) -> tuple[list[Measure | None], int]:
    first = tracks[0][index] if index < len(tracks[0]) else None
    count = first.multi_rest_count if first else 1
    if count > 1 and all(_can_collapse(track, index, count) for track in tracks):
        return [
            replace(
                track[index],
                duration=sum(m.duration for m in track[index : index + count]),
                events=[],
                beats=[],
            )
            for track in tracks
        ], count

    return [_single_measure(track, index) for track in tracks], 1


def _single_measure(track: list[Measure], index: int) -> Measure | None:
    if index >= len(track):
        return None
    measure = track[index]
    if measure.multi_rest_count > 1:
        return replace(measure, multi_rest_count=1)
    return measure


def measure_columns(tracks: list[list[Measure]], minimum_width: float) -> list[_Cell]:
    limit = max(map(len, tracks), default=0)
    cells: list[_Cell] = []
    source = 0
    while source < limit:
        measures, span = _column(tracks, source)
        present = [m for m in measures if m is not None]
        cells.append(
            _Cell(
                len(cells),
                measures,
                minimum_width,
                forced_system=any(m.new_system for m in present),
                forced_page=any(m.new_page for m in present),
                collapsed_before=source - len(cells),
            )
        )
        source += span
    return cells
