"""按实际写出的记号顺序建立字符区间和原谱对象之间的映射。"""

from __future__ import annotations
from .event_anchors import (
    AnchorLine,
    _collect_single_event,
    _append_event_anchors,
    _group_anchors,
)
from .emission_lanes import WrittenMeasure
from ...notation.range_marks import mask_commands, written_event

import re

from ....models.common.types import (
    AccidentalMode,
    PolyphonyMode,
)
from ....models.provenance.schemas import TextAnchor
from ....models.score import Event, JianpuScore, Measure
from .anchor_ranges import AnchorRanges
from .emission_lanes import (
    _measure_event_groups,
    written_measures,
)
from .event_tokens import (
    _collect_tuplet_events,
    _full_measure_rest,
    _is_complete_tuplet,
)


def _text_anchors(
    score: JianpuScore,
    text: str,
    *,
    accidental_mode: AccidentalMode,
    polyphony_mode: PolyphonyMode = "auto",
) -> list[TextAnchor]:
    anchors = _text_anchors_raw(score, text, accidental_mode, polyphony_mode)
    for anchor in anchors:
        anchor.start_utf16 = _utf16_offset(text, anchor.start_utf16)
        anchor.end_utf16 = _utf16_offset(text, anchor.end_utf16)
    anchors.sort(key=lambda anchor: (anchor.start_utf16, anchor.end_utf16))
    return anchors


def _text_anchors_raw(
    score: JianpuScore,
    text: str,
    accidental_mode: AccidentalMode,
    polyphony_mode: PolyphonyMode = "auto",
) -> list[TextAnchor]:
    if not score.measures:
        return []

    lines = text.splitlines(keepends=True)
    measures = list(written_measures(score))
    first_measure_line = _first_measure(lines, measures)
    if first_measure_line < 0:
        return []

    anchors = AnchorRanges()
    line_offset = sum(len(line) for line in lines[:first_measure_line])

    line_index = first_measure_line
    for item in measures:
        measure = item.measure
        if item.tempo_line is not None:
            line_offset += len(lines[line_index])
            line_index += 1
        line = lines[line_index].rstrip("\r\n")

        row = AnchorLine(anchors, line, line_offset, accidental_mode)
        if measure.multi_rest_count > 1:
            _rest_anchors(row, score, item)
        else:
            _lane_anchors(row, score, item, polyphony_mode)
        line_offset += len(lines[line_index])
        line_index += 1
    return anchors.items


def _collect_measure_line_anchors(
    row: AnchorLine, event_cursor: int, events: list[Event], measure: Measure
) -> int:
    index = 0
    full_rest = _full_measure_rest(events, measure)
    while index < len(events):
        event = events[index]
        if (
            event is not full_rest
            and event.kind == "rest"
            and event.hidden
            and event.tuplet_id is None
        ):
            index += 1
            continue
        group = (
            _collect_tuplet_events(events, index)
            if event.tuplet_start and event.tuplet_count
            else []
        )
        if _is_complete_tuplet(group):
            event_cursor = _group_anchors(row, group, event_cursor)
            index += len(group)
            continue

        event_cursor = _collect_single_event(
            row, event_cursor, event, event is full_rest
        )
        index += 1
    return event_cursor


def _utf16_offset(text: str, offset: int) -> int:
    return len(text[:offset].encode("utf-16-le")) // 2


def _rest_anchors(row: AnchorLine, score: JianpuScore, item: WrittenMeasure) -> None:
    line = row.line
    measure_index, measure = item.index, item.measure
    positions = [match.start() for match in re.finditer(r"\bw0\b", line)]
    for rest in score.measures[
        measure_index : measure_index + measure.multi_rest_count
    ]:
        for lane, event in enumerate(rest.events):
            position = positions[min(lane, len(positions) - 1)]
            _append_event_anchors(row, event, "w0", position, position)


def _lane_anchors(
    row: AnchorLine,
    score: JianpuScore,
    item: WrittenMeasure,
    polyphony_mode: PolyphonyMode,
) -> None:
    measure_index, measure = item.index, item.measure
    event_cursor = item.body_offset
    event_groups = _measure_event_groups(
        score.measures,
        measure_index,
        polyphony_mode,
        has_leading_declaration=bool(item.lead_tokens or item.tempo_line),
    )
    line = mask_commands(row.line, measure, row.anchors.items, row.line_offset)
    row = AnchorLine(row.anchors, line, row.line_offset, row.accidental_mode)
    for lane_index, events in enumerate(event_groups):
        if lane_index:
            event_cursor = max(event_cursor, line.find("&", event_cursor) + 1)
        events = [written_event(event) for event in events]
        event_cursor = _collect_measure_line_anchors(row, event_cursor, events, measure)


def _first_measure(lines: list[str], measures: list[WrittenMeasure]) -> int:
    body_end = len(lines)
    for index, line in enumerate(lines):
        if re.match(r"^[ 	]*/(?:L|C):", line):
            body_end = index
            break
    while body_end > 0 and not lines[body_end - 1].strip():
        body_end -= 1
    measure_lines = len(measures) + sum(
        item.tempo_line is not None for item in measures
    )
    return body_end - measure_lines
