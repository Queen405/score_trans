"""按 XML 文档顺序读取小节。游标和倚音队列在每个小节重建，跨小节的连音状态由声部持有。"""

from __future__ import annotations
from dataclasses import dataclass, field

import logging
import xml.etree.ElementTree as ET
from fractions import Fraction

from ....models.score import (
    Event,
    JianpuPitch,
    Measure,
    TextBlock,
)
from ....utils.warnings import localized_warning
from ...xml_utils import (
    _local_name,
    _q,
    _text,
)
from .harmony import parse_musicxml_harmonies
from .directions import (
    _timed_direction_blocks,
    _is_dynamic_name,
)
from .grace import GraceNotes, Lane
from .note_marks import merge_chord_tone, read_note_lyrics, read_note_marks
from .pitch import _duration_from_child, _note_pitch
from .sources import _first_source, _note_provenance
from .structure import _is_yes
from .tuplet_spans import TupletState
from .tuplets import (
    read_tuplet_ratio,
    _recover_unmarked_time_modified_tuplets,
)

logger = logging.getLogger(__name__)


def _new_event(
    note: ET.Element,
    ns: str,
    target_key: str,
    measure: Measure,
    duration: Fraction,
) -> Event:
    rest_element = note.find(_q(ns, "rest"))
    if rest_element is not None:
        measure_rest = _is_yes(rest_element.get("measure"))
        event = Event(
            kind="rest",
            duration=duration,
            measure_rest=measure_rest and duration == measure.duration,
        )
        if note.get("print-object") == "no":
            event.hidden = True
    else:
        pitch = _note_pitch(note, ns, target_key)
        event = Event(kind="note", duration=duration, pitches=[pitch] if pitch else [])
    return event


def _note_lane(note: ET.Element, ns: str) -> Lane:
    return (
        _text(note.find(_q(ns, "staff"))) or "1",
        _text(note.find(_q(ns, "voice"))) or "1",
    )


def _grace_pitch(note: ET.Element, ns: str, target_key: str) -> JianpuPitch | None:
    pitch = _note_pitch(note, ns, target_key)
    if pitch is not None:
        origins = _note_provenance(note)
        pitch.source_id = _first_source(origins, "note")
        pitch.accidental_source_id = _first_source(origins, "accidental")
    return pitch


def _backup_chord_target(
    parsed: list[tuple[ET.Element, Event]],
    note: ET.Element,
    ns: str,
    cursor: Fraction,
    duration: Fraction,
) -> Event | None:
    """用 backup 重写同声线同一时段的音也属于和弦，但需再次推进游标。"""
    if not parsed or note.find(_q(ns, "pitch")) is None:
        return None
    previous_note, previous = parsed[-1]
    if (
        previous.kind != "note"
        or previous.start != cursor
        or previous.duration != duration
    ):
        return None
    return previous if _note_lane(previous_note, ns) == _note_lane(note, ns) else None


def _chord_member(
    leader: Event | None, members: dict[Fraction, Event], duration: Fraction
) -> Event | None:
    if leader is None or leader.kind != "note":
        return None
    return members.get(duration, leader)


def _read_measure_events(
    xml_measure: ET.Element,
    ns: str,
    divisions: int,
    measure: Measure,
    tuplets: TupletState,
) -> None:
    reader = _MeasureReader(ns, divisions, measure, tuplets)
    for child in xml_measure:
        reader.read(child)
    reader.graces.finish(measure.source_number)
    _recover_unmarked_time_modified_tuplets(
        reader.parsed_notes, ns, measure.source_number
    )
    _assign_dynamics(measure)


def _assign_dynamics(measure: Measure) -> None:
    """按谱表、声部与时间分配力度，避免 backup 前的音符消耗另一行的力度。"""
    events = sorted(
        (e for e in measure.events if not e.hidden), key=lambda e: e.start or 0
    )
    explicit = {id(e) for e in events if e.dynamic}
    for b in sorted(measure.text_blocks, key=lambda b: b.start or 0):
        if b.role != "expression" or not _is_dynamic_name(b.text.strip()):
            continue
        matches = _matching_events(events, b)
        if not matches:
            continue
        simultaneous = [e for e in matches if e.start == matches[0].start]
        target = next((e for e in simultaneous if not e.dynamic), matches[0])
        _apply_direction(target, b, measure.source_number, id(target) in explicit)


def _apply_direction(
    target: Event, block: TextBlock, number: str, explicit: bool
) -> None:
    value = block.text.strip()
    previous = target.dynamic
    _place_dynamic(target, value, number, explicit)
    if target.dynamic != value or not block.direction_sources:
        return
    if previous != value:
        target.source_roles.pop("dynamic", None)
    sources = target.source_roles.setdefault("dynamic", [])
    sources.extend(key for key in block.direction_sources if key not in sources)


def _place_dynamic(target: Event, value: str, number: str, explicit: bool) -> None:
    if target.dynamic and target.dynamic != value:
        localized_warning(
            logger,
            "warning.conflictingDynamics",
            "第 %s 小节同一音有多个力度，已保留 %s，另一个力度为 %s。",
            measure=number,
            kept=target.dynamic if explicit else value,
            other=value if explicit else target.dynamic,
        )
    if not explicit:
        target.dynamic = value


def _matching_events(events: list[Event], block: TextBlock) -> list[Event]:
    return [
        e
        for e in events
        if (e.start or 0) >= (block.start or 0)
        and (not block.staff or (e.staff or "1") == block.staff)
        and (not block.direction_voice or (e.voice or "1") == block.direction_voice)
    ]


@dataclass(slots=True)
class _MeasureReader:
    ns: str
    divisions: int
    measure: Measure
    tuplets: TupletState
    cursor: Fraction = Fraction()
    graces: GraceNotes = field(default_factory=GraceNotes)
    last_event: Event | None = None
    chord_members: dict[Fraction, Event] = field(default_factory=dict)
    parsed_notes: list[tuple[ET.Element, Event]] = field(default_factory=list)

    def read(self, child: ET.Element) -> None:
        tag = _local_name(child.tag)
        if tag in {"backup", "forward"}:
            distance = _duration_from_child(child, self.ns, self.divisions)
            self.cursor += -distance if tag == "backup" else distance
            self.last_event = None
            self.graces.trailing_lane = None
            return
        if tag == "direction":
            self.measure.text_blocks.extend(
                _timed_direction_blocks(
                    child,
                    self.ns,
                    self.measure.display_number,
                    self.cursor,
                    self.divisions,
                )
            )
            return
        if tag == "harmony":
            blocks = parse_musicxml_harmonies(
                child, self.ns, self.cursor, self.measure.display_number, self.divisions
            )
            _append_harmony_blocks(self.measure, blocks)
            return
        if tag != "note":
            return

        note = child
        lane = _note_lane(note, self.ns)
        grace = note.find(_q(self.ns, "grace"))
        if grace is not None:
            pitch = _grace_pitch(note, self.ns, self.measure.target_key)
            self.graces.add(lane, grace, pitch, self.measure.source_number)
            self.last_event = None
            return
        self._timed_note(note, lane)

    def _timed_note(self, note: ET.Element, lane: Lane) -> None:
        self.graces.trailing_lane = None
        raw_duration = _duration_from_child(note, self.ns, self.divisions)
        duration = raw_duration if raw_duration > 0 else Fraction(1)
        explicit_chord = note.find(_q(self.ns, "chord")) is not None
        target = (
            _chord_member(self.last_event, self.chord_members, duration)
            if explicit_chord
            else _backup_chord_target(
                self.parsed_notes, note, self.ns, self.cursor, duration
            )
        )
        if target is not None and target.duration == duration:
            merge_chord_tone(note, self.ns, self.measure.target_key, target)
            if not explicit_chord:
                self.cursor += raw_duration
                self.last_event = target
                self.chord_members.clear()
            return

        self._add_event(note, lane, target, raw_duration)

    def _add_event(
        self, note: ET.Element, lane: Lane, target: Event | None, raw_duration: Fraction
    ) -> None:
        duration = raw_duration if raw_duration > 0 else Fraction(1)
        event = _new_event(
            note, self.ns, self.measure.target_key, self.measure, duration
        )
        self.graces.attach(lane, event)
        onset = self.cursor if target is None or target.start is None else target.start
        event.start = onset
        read_note_marks(note, self.ns, event, self.measure, self.tuplets)
        read_tuplet_ratio(note, self.ns, event)
        read_note_lyrics(note, self.ns, event, self.measure, onset)
        self.measure.events.append(event)
        self.parsed_notes.append((note, event))
        if target is not None:
            # 和弦内短音不能延长至主音时值。同一时值的短音仍写在同一声线。
            event.voice = f"{event.voice or target.voice or '1'}:chord:{duration}"
            event.staff = event.staff or target.staff
            self.chord_members[duration] = event
        else:
            self.chord_members.clear()
            self.last_event = event
            self.cursor += raw_duration


def _append_harmony_blocks(measure: Measure, blocks: list[TextBlock]) -> None:
    for block in blocks:
        same_position = [
            b
            for b in measure.text_blocks
            if b.role == "chord"
            and b.bbox is None
            and b.start == block.start
            and (b.staff or "") == (block.staff or "")
        ]
        if any(b.text == block.text for b in same_position):
            continue
        used_lanes = {b.direction_lane for b in same_position}
        lane = 1
        while lane in used_lanes:
            lane += 1
        block.direction_lane = lane
        measure.text_blocks.append(block)
