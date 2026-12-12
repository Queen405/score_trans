"""把同时发声的事件放在同一时间轴，换声部之前先恢复小节游标。"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from fractions import Fraction

from ...models.score import (
    Event,
    Measure,
    TextBlock,
)
from .xml_directions import _append_direction_xml, _block_start, _has_matching_direction
from .xml_notes import _append_event_xml


def _append_measure_timeline(
    parent: ET.Element,
    measure: Measure,
    direction_blocks: list[TextBlock],
    measure_key: str,
    divisions: int,
) -> None:
    groups = _event_timeline_groups(measure.events)
    if not groups:
        cursor = Fraction(0, 1)
        for block in direction_blocks:
            block_start = _block_start(block)
            cursor = _append_cursor_move(parent, cursor, block_start, divisions)
            _append_direction_xml(parent, block)
        return

    emit_voice = len(groups) > 1 or any(
        event.voice is not None for event in measure.events
    )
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
    cursor = Fraction(0, 1)
    for group_index, ((staff, voice), events) in enumerate(groups.items()):
        output_voice = voice if emit_voice else None
        if group_index:
            cursor = _append_cursor_move(parent, cursor, Fraction(0, 1), divisions)

        timeline: list[tuple[Fraction, int, int, Event | TextBlock]] = [
            (start, 1, source_index, event) for source_index, event, start in events
        ]
        if group_index == 0:
            timeline.extend(
                (_block_start(block), 0, block_index, block)
                for block_index, block in enumerate(direction_blocks)
            )
        timeline.sort(key=lambda item: (item[0], item[1], item[2]))

        group_span = Fraction(0, 1)
        for start, _, _, item in timeline:
            cursor = _append_cursor_move(
                parent,
                cursor,
                start,
                divisions,
                voice=output_voice,
                staff=staff,
            )
            if isinstance(item, TextBlock):
                _append_direction_xml(parent, item)
                group_span = max(group_span, start)
                continue
            _append_event_xml(
                parent,
                item,
                measure_key,
                divisions,
                suppress_dynamic=_has_matching_direction(
                    item,
                    start,
                    direction_blocks,
                ),
                output_voice=output_voice,
                output_staff=item.staff or staff,
            )
            cursor = start + item.duration
            group_span = max(group_span, cursor)
        cursor = _append_cursor_move(
            parent,
            cursor,
            group_span,
            divisions,
            voice=output_voice,
            staff=staff,
        )

    last_staff, last_voice = next(reversed(groups))
    _append_cursor_move(
        parent,
        cursor,
        overall_span,
        divisions,
        voice=last_voice if emit_voice else None,
        staff=last_staff,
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
    voice: str | None = None,
    staff: str | None = None,
) -> Fraction:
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
