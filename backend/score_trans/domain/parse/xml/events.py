"""按 XML 文档顺序读取小节。游标和倚音队列在每个小节重建，跨小节的连音状态由声部持有。"""

from __future__ import annotations
from dataclasses import dataclass, field

import logging
import xml.etree.ElementTree as ET
from fractions import Fraction

from ....models.score import (
    DocumentState,
    Event,
    Measure,
    TextBlock,
)
from ....utils.warnings import localized_warning
from ...xml_utils import (
    _local_name,
    _q,
)
from .harmony import parse_musicxml_harmonies
from .directions import _assign_dynamics, _timed_direction_blocks
from ...score.voices import _is_lane_event, lane_key
from .grace import GraceNotes, Lane
from .note_marks import merge_chord_tone, read_note_lyrics, read_note_marks
from .part_attributes import (
    PartContext,
    _read_mid_measure_attributes,
)
from .pitch import _duration_from_child, _note_lane, _note_pitch, _read_note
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


def _chord_target(leader: Event | None) -> Event | None:
    return leader if leader is not None and leader.kind == "note" else None


def _read_measure_events(
    xml_measure: ET.Element,
    context: PartContext,
    measure: Measure,
    tuplets: TupletState,
) -> None:
    state = context.state or DocumentState()
    ns = context.ns
    reader = _MeasureReader(
        ns,
        state.divisions,
        measure,
        tuplets,
        context=context,
        state=state,
        index=context.index,
    )
    for child in xml_measure:
        reader.read(child)
    reader.graces.finish(measure.source_number)
    _recover_unmarked_time_modified_tuplets(
        reader.parsed_notes, ns, measure.source_number
    )
    _assign_dynamics(measure)


def _stream_overlap(reader: _MeasureReader, event: Event) -> bool:
    key = lane_key(event)
    return any(
        _is_lane_event(prev)
        and lane_key(prev) == key
        and (prev.start or Fraction(0)) < (event.start or Fraction(0)) + event.duration
        and (prev.start or Fraction(0)) + prev.duration > event.start
        for prev in reader.measure.events
    )


@dataclass(slots=True)
class _MeasureReader:
    ns: str
    divisions: int
    measure: Measure
    tuplets: TupletState
    cursor: Fraction = Fraction()
    graces: GraceNotes = field(default_factory=GraceNotes)
    last_event: Event | None = None
    parsed_notes: list[tuple[ET.Element, Event]] = field(default_factory=list)
    context: PartContext | None = None
    state: DocumentState | None = None
    index: int = 0
    saw_note: bool = False
    mid_notified: bool = False
    stream_index: int = 0

    def _maybe_start_stream(self) -> None:
        """A backward cursor reset that overlaps the default voice opens a new stream."""
        if any(
            _is_lane_event(e)
            and lane_key(e) == (None, "1")
            and (e.start or Fraction(0)) + e.duration > self.cursor
            for e in self.measure.events
        ):
            self.stream_index += 1

    def _assign_stream_voice(self, event: Event) -> None:
        """Split an overlapping same-voice stream instead of serializing it overfull."""
        if not _stream_overlap(self, event):
            return
        if self.stream_index == 0:
            self.stream_index = 1
        event.voice = f"{event.voice or '1'}:stream:{self.stream_index}"

    def read(self, child: ET.Element) -> None:
        tag = _local_name(child.tag)
        if tag == "attributes":
            _read_mid_measure_attributes(self, child)
            return
        if tag in {"backup", "forward"}:
            distance = _duration_from_child(child, self.ns, self.divisions)
            self.cursor += -distance if tag == "backup" else distance
            if tag == "backup" and distance > 0:
                self._maybe_start_stream()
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
                child,
                self.ns,
                self.cursor,
                self.measure,
                self.divisions,
            )
            _append_harmony_blocks(self.measure, blocks)
            return
        if tag != "note":
            return
        _read_note(self, child)

    def _timed_note(self, note: ET.Element, lane: Lane) -> None:
        self.graces.trailing_lane = None
        raw_duration = _duration_from_child(note, self.ns, self.divisions)
        duration = raw_duration if raw_duration > 0 else Fraction(1)
        explicit_chord = note.find(_q(self.ns, "chord")) is not None
        target = (
            _chord_target(self.last_event)
            if explicit_chord
            else _backup_chord_target(
                self.parsed_notes, note, self.ns, self.cursor, duration
            )
        )
        if target is not None:
            if target.duration != duration:
                # 简谱和弦共享一个时值；保留主音时值，避免把成员拆成假声部。
                localized_warning(
                    logger,
                    "warning.chordDuration",
                    "第 %s 小节和弦成员时值 %s 与主音 %s 不同，已按主音时值合并",
                    measure=self.measure.source_number,
                    actual=str(duration),
                    expected=str(target.duration),
                )
            merge_chord_tone(note, self.ns, self.measure.target_key, target)
            if not explicit_chord:
                self.cursor += raw_duration
                self.last_event = target
            return

        self._add_event(note, lane, raw_duration)

    def _add_event(self, note: ET.Element, lane: Lane, raw_duration: Fraction) -> None:
        duration = raw_duration if raw_duration > 0 else Fraction(1)
        event = _new_event(
            note, self.ns, self.measure.target_key, self.measure, duration
        )
        self.graces.attach(lane, event)
        event.start = self.cursor
        read_note_marks(note, self.ns, event, self.measure, self.tuplets)
        read_tuplet_ratio(note, self.ns, event)
        self._assign_stream_voice(event)
        read_note_lyrics(note, self.ns, event, self.measure, self.cursor)
        self.measure.events.append(event)
        self.parsed_notes.append((note, event))
        self.last_event = event
        self.cursor += raw_duration


def _same_position_blocks(measure: Measure, block: TextBlock) -> list[TextBlock]:
    return [
        b
        for b in measure.text_blocks
        if b.role == "chord"
        and b.bbox is None
        and b.start == block.start
        and (b.staff or "") == (block.staff or "")
    ]


def _append_harmony_blocks(measure: Measure, blocks: list[TextBlock]) -> None:
    for block in blocks:
        same_position = _same_position_blocks(measure, block)
        if any(b.text == block.text for b in same_position):
            continue
        used_lanes = {b.direction_lane for b in same_position}
        lane = 1
        while lane in used_lanes:
            lane += 1
        block.direction_lane = lane
        measure.text_blocks.append(block)
