"""把同时发声的事件放在同一时间轴，换声部之前先恢复小节游标。"""

from __future__ import annotations
from dataclasses import dataclass
from .notes import OutputLane, NoteTiming

import xml.etree.ElementTree as ET
from fractions import Fraction

from ....models.score import (
    Event,
    Measure,
    TextBlock,
)
from .directions import _append_direction_xml, _block_start, _has_matching_direction
from .harmony import append_harmony_xml
from .notes import _append_event_xml


@dataclass(frozen=True, slots=True)
class _Timeline:
    parent: ET.Element
    key: str
    divisions: int
    directions: list[TextBlock]
    chords: list[TextBlock]


def _append_measure_timeline(
    parent: ET.Element,
    measure: Measure,
    direction_blocks: list[TextBlock],
    measure_key: str,
    divisions: int,
    chord_blocks: list[TextBlock] | None = None,
) -> None:
    chords = chord_blocks or []
    groups = _event_timeline_groups(measure.events)
    if not groups:
        cursor = Fraction(0, 1)
        ordered = sorted(
            [*chords, *direction_blocks],
            key=lambda b: (_block_start(b), 0 if b.role == "chord" else 1),
        )
        for block in ordered:
            cursor = _append_cursor_move(parent, cursor, _block_start(block), divisions)
            _append_block_xml(parent, block)
        return

    emit_voice = len(groups) > 1 or any(
        event.voice is not None for event in measure.events
    )
    overall_span = _timeline_span(groups, [*direction_blocks, *chords])
    context = _Timeline(parent, measure_key, divisions, direction_blocks, chords)
    cursor = Fraction(0, 1)
    for group_index, ((staff, voice), events) in enumerate(groups.items()):
        lane = OutputLane(voice if emit_voice else None, staff)
        if group_index:
            cursor = _append_cursor_move(parent, cursor, Fraction(0, 1), divisions)

        timeline = _timeline(events, group_index, direction_blocks, chords)

        cursor = _write_lane(context, lane, timeline, cursor)

    last_staff, last_voice = next(reversed(groups))
    _append_cursor_move(
        parent,
        cursor,
        overall_span,
        divisions,
        lane=OutputLane(last_voice if emit_voice else None, last_staff),
    )


def _event_timeline_groups(
    events: list[Event],
) -> dict[tuple[str | None, str], list[tuple[int, Event, Fraction]]]:
    groups: dict[
        tuple[str | None, str],
        list[tuple[int, Event, Fraction]],
    ] = {}
    group_ends: dict[tuple[str | None, str], Fraction] = {}
    first_key: tuple[str | None, str] | None = None
    for source_index, event in enumerate(events):
        if (
            event.generated
            and event.voice is None
            and event.staff is None
            and first_key is not None
        ):
            key = first_key
        else:
            key = (event.staff, event.voice or "1")
        if first_key is None:
            first_key = key
        start = (
            event.start
            if event.start is not None
            else group_ends.get(key, Fraction(0, 1))
        )
        groups.setdefault(key, []).append((source_index, event, start))
        group_ends[key] = max(
            group_ends.get(key, Fraction(0, 1)), start + event.duration
        )
    return groups


def _append_cursor_move(
    parent: ET.Element,
    cursor: Fraction,
    target: Fraction,
    divisions: int,
    *,
    lane: OutputLane = OutputLane(),
) -> Fraction:
    voice, staff = lane.voice, lane.staff
    if target == cursor:
        return cursor
    if target < cursor:
        move = ET.SubElement(parent, "backup")
        duration = cursor - target
    else:
        move = ET.SubElement(parent, "forward")
        duration = target - cursor
    ET.SubElement(move, "duration").text = str(max(1, int(duration * divisions)))
    if target > cursor:
        if voice:
            ET.SubElement(move, "voice").text = voice
        if staff:
            ET.SubElement(move, "staff").text = staff
    return target


def _timeline(
    events: list[tuple[int, Event, Fraction]],
    group_index: int,
    direction_blocks: list[TextBlock],
    chord_blocks: list[TextBlock],
) -> list[tuple[Fraction, int, int, Event | TextBlock]]:
    timeline: list[tuple[Fraction, int, int, Event | TextBlock]] = [
        (start, 2, source_index, event) for source_index, event, start in events
    ]
    if group_index == 0:
        timeline.extend(
            (_block_start(block), 1, block_index, block)
            for block_index, block in enumerate(direction_blocks)
        )
        timeline.extend(
            (_block_start(block), 0, block_index, block)
            for block_index, block in enumerate(chord_blocks)
        )
    timeline.sort(key=lambda item: (item[0], item[1], item[2]))
    return timeline


def _append_block_xml(parent: ET.Element, block: TextBlock) -> None:
    if block.role == "chord":
        append_harmony_xml(parent, block)
    else:
        _append_direction_xml(parent, block)


def _write_lane(
    context: _Timeline,
    lane: OutputLane,
    timeline: list[tuple[Fraction, int, int, Event | TextBlock]],
    cursor: Fraction,
) -> Fraction:
    parent, measure_key, divisions, direction_blocks = (
        context.parent,
        context.key,
        context.divisions,
        context.directions,
    )
    group_span = Fraction(0, 1)
    for start, _, _, item in timeline:
        cursor = _append_cursor_move(parent, cursor, start, divisions, lane=lane)
        if isinstance(item, TextBlock):
            _append_block_xml(parent, item)
            group_span = max(group_span, start)
            continue
        _append_event_xml(
            parent,
            item,
            NoteTiming(measure_key, divisions),
            suppress_dynamic=_has_matching_direction(
                item,
                start,
                direction_blocks,
            ),
            lane=OutputLane(lane.voice, item.staff or lane.staff),
        )
        cursor = start + item.duration
        group_span = max(group_span, cursor)
    cursor = _append_cursor_move(parent, cursor, group_span, divisions, lane=lane)
    return cursor


def _timeline_span(
    groups: dict[tuple[str | None, str], list[tuple[int, Event, Fraction]]],
    direction_blocks: list[TextBlock],
) -> Fraction:
    overall_span = max(
        (
            start + event.duration
            for events in groups.values()
            for _, event, start in events
        ),
        default=Fraction(0, 1),
    )
    overall_span = max(
        [overall_span, *(_block_start(block) for block in direction_blocks)]
    )
    return overall_span
