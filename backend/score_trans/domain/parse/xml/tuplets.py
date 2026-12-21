"""根据时值比例和符杠恢复未标明边界的连音组。"""

from __future__ import annotations

import logging
import re
import xml.etree.ElementTree as ET
from typing import cast

from ....models.score import (
    Beam,
    BeamStatus,
    Event,
    TupletSpan,
)
from ...xml_utils import (
    _q,
    _text,
)

# 插入的音符来自未识别字形，其 MusicXML id 形如
# ``st__n-s1-g7`` 或 ``st__n-s1-p827-377``。后者是导出阶段为
# “虚拟音符头扫描位置”生成的稳定定位 ID，不能按纯数字 inter ID 解析。
# 因此 note provenance 同时允许 Audiveris inter（i）、glyph（g）和
# probe/window（p）三种来源。
_PROVENANCE_PART_RE = re.compile(
    r"(?:^|__)(?P<role>[a-z]+)\d*-s(?P<sheet>\d+)-"
    r"(?P<token>(?:[ig]\d+|p\d+-\d+))"
)


logger = logging.getLogger(__name__)


def _recover_unmarked_time_modified_tuplets(
    parsed_notes: list[tuple[ET.Element, Event]],
    ns: str,
    measure_number: str,
) -> None:
    notes_by_voice_staff: dict[
        tuple[str, str],
        list[tuple[ET.Element, Event]],
    ] = {}
    for note, event in parsed_notes:
        key = (event.voice or "1", event.staff or "")
        notes_by_voice_staff.setdefault(key, []).append((note, event))

    group_counter = 0
    for (voice, staff), note_events in notes_by_voice_staff.items():
        group_counter = _beam_groups(
            note_events, ns, measure_number, (voice, staff), group_counter
        )

        group_counter = _ratio_groups(
            note_events, measure_number, (voice, staff), group_counter
        )


def _recover_pending_time_modified_groups(
    pending: list[tuple[ET.Element, Event]],
    ratio: tuple[int, int] | None,
    measure_number: str,
    lane: tuple[str, str],
    group_counter: int,
) -> int:
    voice, staff = lane
    if not pending or ratio is None:
        return group_counter
    actual_count, _normal_count = ratio
    cursor = 0
    while cursor < len(pending):
        group = pending[cursor : cursor + actual_count]
        if _recover_time_modified_group(
            group,
            measure_number,
            voice,
            staff,
            group_counter,
        ):
            group_counter += 1
        cursor += len(group)
    return group_counter


def _recover_time_modified_group(
    note_events: list[tuple[ET.Element, Event]],
    measure_number: str,
    voice: str,
    staff: str,
    group_counter: int,
) -> bool:
    if not note_events:
        return False
    events = [event for _note, event in note_events]
    ratio = _event_tuplet_ratio(events[0])
    if ratio is None or any(
        event.tuplet_id is not None or _event_tuplet_ratio(event) != ratio
        for event in events
    ):
        return False
    actual_count, normal_count = ratio
    group_id = (
        f"{measure_number}:recovered:{voice}:{staff or 'default'}:{group_counter}"
    )
    for index, event in enumerate(events):
        event.tuplet_id = group_id
        event.tuplet_count = actual_count
        event.tuplet_normal_count = normal_count
        event.tuplet_index = index
        event.tuplet_start = index == 0
        event.tuplet_stop = index == len(events) - 1
        event.tuplet_spans = [
            TupletSpan(
                id=group_id,
                start=event.tuplet_start,
                stop=event.tuplet_stop,
            )
        ]
    return True


def _event_tuplet_ratio(event: Event) -> tuple[int, int] | None:
    actual_count = event.tuplet_count
    normal_count = event.tuplet_normal_count
    if (
        actual_count is None
        or normal_count is None
        or actual_count <= 0
        or normal_count <= 0
        or actual_count == normal_count
    ):
        return None
    return actual_count, normal_count


def _beam_status(note: ET.Element, ns: str, number: str) -> str | None:
    for beam in note.findall(_q(ns, "beam")):
        if (beam.get("number") or "1") == number:
            return (_text(beam) or "").casefold()
    return None


def _read_beams(note: ET.Element, ns: str) -> list[Beam]:
    beams: list[Beam] = []
    for beam in note.findall(_q(ns, "beam")):
        status = (_text(beam) or "").casefold()
        if status not in {
            "begin",
            "continue",
            "end",
            "forward-hook",
            "backward-hook",
        }:
            continue
        beams.append(
            Beam(
                number=beam.get("number") or "1",
                status=cast(BeamStatus, status),
            )
        )
    return beams


def read_tuplet_ratio(note: ET.Element, ns: str, event: Event) -> None:
    """duration 已是实际演奏时值，比例只用于连音组记谱。"""
    time_modification = note.find(_q(ns, "time-modification"))
    if time_modification is not None:
        actual_notes = _text(time_modification.find(_q(ns, "actual-notes")))
        if actual_notes and actual_notes.isdigit():
            event.tuplet_count = int(actual_notes)
        normal_notes = _text(time_modification.find(_q(ns, "normal-notes")))
        if normal_notes and normal_notes.isdigit():
            event.tuplet_normal_count = int(normal_notes)


def _beam_groups(
    note_events: list[tuple[ET.Element, Event]],
    ns: str,
    measure_number: str,
    lane: tuple[str, str],
    group_counter: int,
) -> int:
    voice, staff = lane
    beam_group: list[tuple[ET.Element, Event]] = []
    for note_event in note_events:
        beam_status = _beam_status(note_event[0], ns, "1")
        if beam_status == "begin":
            beam_group = [note_event]
            continue
        if beam_status == "continue" and beam_group:
            beam_group.append(note_event)
            continue
        if beam_status == "end" and beam_group:
            beam_group.append(note_event)
            if _recover_time_modified_group(
                beam_group,
                measure_number,
                voice,
                staff,
                group_counter,
            ):
                group_counter += 1
            beam_group = []
            continue
        beam_group = []
    return group_counter


def _ratio_groups(
    note_events: list[tuple[ET.Element, Event]],
    measure_number: str,
    lane: tuple[str, str],
    group_counter: int,
) -> int:

    pending: list[tuple[ET.Element, Event]] = []
    pending_ratio: tuple[int, int] | None = None
    for note_event in note_events:
        event = note_event[1]
        ratio = _event_tuplet_ratio(event)
        if event.tuplet_id is not None or ratio is None:
            group_counter = _recover_pending_time_modified_groups(
                pending,
                pending_ratio,
                measure_number,
                lane,
                group_counter,
            )
            pending = []
            pending_ratio = None
            continue
        if pending_ratio is not None and ratio != pending_ratio:
            group_counter = _recover_pending_time_modified_groups(
                pending,
                pending_ratio,
                measure_number,
                lane,
                group_counter,
            )
            pending = []
        pending.append(note_event)
        pending_ratio = ratio
    return _recover_pending_time_modified_groups(
        pending, pending_ratio, measure_number, lane, group_counter
    )
