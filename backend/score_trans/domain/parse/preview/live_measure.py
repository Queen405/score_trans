"""即时预览按书写单元定位，保留连续休止和跨小节跳房子的显示语义。"""

from __future__ import annotations

from dataclasses import replace

from ....models.score import Measure
from ...notation.endings import MAX_NOTATION_ENDING_MEASURES, ending_spans


def preview_measure_index(
    measures: list[Measure], cursor: int, lyric_index: int | None
) -> int:
    """合并休止的各物理小节共享源码区间，光标应选中整段的首小节。"""
    index = selected = 0
    while True:
        measure = measures[index]
        following = index + measure.multi_rest_count
        if lyric_index is not None:
            selected = index
            if lyric_index < following:
                return selected
        elif (
            measure.source_end_utf16 is not None and measure.source_end_utf16 <= cursor
        ):
            selected = following
        elif (
            measure.source_start_utf16 is not None
            and measure.source_start_utf16 <= cursor
        ):
            selected = index
        if following >= len(measures):
            return min(selected, index)
        index = following


def preview_measures(measures: list[Measure], index: int) -> list[Measure]:
    """出版引擎按物理小节累计时值，并在绘制时合并连续休止。"""
    count = measures[index].multi_rest_count
    if count > 1:
        return measures[index : index + count]
    return [_project_ending_to_live_measure(measures, index)]


def _project_ending_to_live_measure(
    measures: list[Measure], measure_index: int
) -> Measure:
    """Clip the full-score ending context onto the one-measure live preview."""
    measure = measures[measure_index]
    span = next(
        (
            item
            for item in ending_spans(
                measures, max_measures=MAX_NOTATION_ENDING_MEASURES
            )
            if item.start <= measure_index <= item.stop
        ),
        None,
    )
    projected = replace(
        measure,
        ending_start=None,
        ending_resume=None,
        ending_stop=None,
        ending_discontinue=None,
    )
    if span is None:
        return projected
    if measure_index == span.start:
        projected.ending_start = span.number
    else:
        projected.ending_resume = span.number
    if measure_index == span.stop and not span.discontinue:
        projected.ending_stop = span.number
    else:
        # A clipped segment never gains a right hook merely because the live
        # preview contains only one measure. Actual discontinue has the same ink.
        projected.ending_discontinue = span.number
    return projected
