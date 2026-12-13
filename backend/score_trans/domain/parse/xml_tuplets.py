"""根据时值比例和符杠恢复未标明边界的连音组。"""

from __future__ import annotations

import logging
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from fractions import Fraction
from typing import cast

from ...models.score import (
    Beam,
    BeamStatus,
    Event,
    TupletSpan,
)
from ..constants import (
    MUSICXML_NO_IMPLICIT_TUPLET_ID,
)
from ..xml_utils import (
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


@dataclass(frozen=True, slots=True)
class _InferredTupletNote:
    duration: Fraction
    group_id: str
    index: int
    count: int = 6
    normal_count: int = 4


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
                    voice,
                    staff,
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
                    voice,
                    staff,
                    group_counter,
                )
                pending = []
            pending.append(note_event)
            pending_ratio = ratio
        group_counter = _recover_pending_time_modified_groups(
            pending,
            pending_ratio,
            measure_number,
            voice,
            staff,
            group_counter,
        )


def _recover_pending_time_modified_groups(
    pending: list[tuple[ET.Element, Event]],
    ratio: tuple[int, int] | None,
    measure_number: str,
    voice: str,
    staff: str,
    group_counter: int,
) -> int:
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


def _infer_unmarked_sextuplets(
    xml_measure: ET.Element,
    ns: str,
    divisions: int,
    beats: int,
    beat_type: int,
) -> dict[ET.Element, _InferredTupletNote]:
    if divisions <= 0 or beats <= 0 or beat_type != 4:
        return {}

    notes_by_voice: dict[str, list[ET.Element]] = {}
    for note in xml_measure.findall(_q(ns, "note")):
        if note.find(_q(ns, "chord")) is not None:
            continue
        voice = _text(note.find(_q(ns, "voice"))) or "1"
        notes_by_voice.setdefault(voice, []).append(note)

    inferred: dict[ET.Element, _InferredTupletNote] = {}
    for voice, notes in notes_by_voice.items():
        if any(
            MUSICXML_NO_IMPLICIT_TUPLET_ID in (note.get("id") or "").split("__")
            or note.find(_q(ns, "time-modification")) is not None
            or note.find(f"{_q(ns, 'notations')}/{_q(ns, 'tuplet')}") is not None
            for note in notes
        ):
            continue
        groups = _complete_six_note_beam_groups(notes, ns)
        if groups is None or len(groups) != beats:
            continue

        notated_duration = Fraction(1, 4)
        allowed_raw_durations = {
            notated_duration,
            notated_duration * Fraction(3, 2),
        }
        raw_durations = [
            Fraction(
                int(_text(note.find(_q(ns, "duration"))) or 0),
                divisions,
            )
            for group in groups
            for note in group
        ]
        expected_duration = Fraction(beats, 1)
        if (
            any(duration not in allowed_raw_durations for duration in raw_durations)
            or sum(raw_durations, start=Fraction(0, 1)) <= expected_duration
        ):
            continue

        actual_duration = notated_duration * Fraction(4, 6)
        if actual_duration * 6 * len(groups) != expected_duration:
            continue
        measure_number = xml_measure.get("number", "")
        for group_index, group in enumerate(groups):
            group_id = f"{measure_number}:implicit-6:{voice}:{group_index}"
            for event_index, note in enumerate(group):
                inferred[note] = _InferredTupletNote(
                    duration=actual_duration,
                    group_id=group_id,
                    index=event_index,
                )
    return inferred


def _complete_six_note_beam_groups(
    notes: list[ET.Element],
    ns: str,
) -> list[list[ET.Element]] | None:
    groups: list[list[ET.Element]] = []
    current: list[ET.Element] = []
    for note in notes:
        if _text(note.find(_q(ns, "type"))) != "16th":
            return None
        first_beam = _beam_status(note, ns, "1")
        second_beam = _beam_status(note, ns, "2")
        if first_beam != second_beam:
            return None
        if first_beam == "begin":
            if current:
                return None
            current = [note]
        elif first_beam == "continue" and current:
            current.append(note)
        elif first_beam == "end" and current:
            current.append(note)
            if len(current) != 6:
                return None
            groups.append(current)
            current = []
        else:
            return None
    return groups if groups and not current else None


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
