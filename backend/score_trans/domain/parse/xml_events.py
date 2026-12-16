"""按 XML 文档顺序读取小节。游标和倚音队列在每个小节重建，跨小节的连音状态由声部持有。"""

from __future__ import annotations

import logging
import xml.etree.ElementTree as ET
from fractions import Fraction

from ...models.score import (
    Event,
    JianpuPitch,
    Measure,
    TextBlock,
)
from ...utils.warnings import localized_warning
from ..xml_utils import (
    _local_name,
    _q,
    _text,
    measure_children,
)
from .xml_directions import (
    _timed_direction_blocks,
    _is_dynamic_name,
)
from .xml_grace import GraceNotes, Lane
from .xml_note_marks import merge_chord_tone, read_note_lyrics, read_note_marks
from .xml_pitch import _duration_from_child, _note_pitch
from .xml_sources import _first_source, _note_provenance
from .xml_structure import _is_yes
from .xml_timing import MeasureClock, apply_note_duration
from .xml_tuplet_spans import TupletState
from .xml_tuplets import (
    _InferredTupletNote,
    _infer_unmarked_sextuplets,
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
        if measure_rest:
            if duration != measure.duration:
                localized_warning(
                    logger,
                    "warning.wholeRest",
                    "整小节休止符原始时长 %s 与小节 %s 不一致，按当前拍号规范化",
                    actual=duration,
                    target=measure.duration,
                )
            duration = measure.duration
        event = Event(
            kind="rest",
            duration=duration,
            measure_rest=measure_rest,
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


def _event_duration(
    note: ET.Element, ns: str, divisions: int, inferred: _InferredTupletNote | None
) -> Fraction:
    duration = (
        inferred.duration
        if inferred is not None
        else Fraction(int(_text(note.find(_q(ns, "duration"))) or 0), divisions)
    )
    return duration if duration > 0 else Fraction(1, 1)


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
    if previous.start != cursor or previous.duration != duration:
        return None
    return previous if _note_lane(previous_note, ns) == _note_lane(note, ns) else None


def _read_measure_events(
    xml_measure: ET.Element,
    ns: str,
    divisions: int,
    target_key: str,
    measure: Measure,
    tuplets: TupletState,
) -> None:
    clock = MeasureClock()
    graces = GraceNotes()
    last_event: Event | None = None

    parsed_notes: list[tuple[ET.Element, Event]] = []
    inferred_tuplets = _infer_unmarked_sextuplets(
        xml_measure,
        ns,
        divisions,
        measure.beats_per_measure,
        measure.beat_type,
    )
    for child in measure_children(xml_measure, ns):
        tag = _local_name(child.tag)
        if tag in {"backup", "forward"}:
            clock.move(
                _duration_from_child(child, ns, divisions), backward=tag == "backup"
            )
            last_event = None
            graces.trailing_lane = None
            continue
        cursor = clock.cursor
        if tag == "direction":
            measure.text_blocks.extend(
                _timed_direction_blocks(
                    child, ns, measure.display_number, cursor, divisions
                )
            )
            continue
        if tag != "note":
            continue

        note = child
        lane = _note_lane(note, ns)
        grace = note.find(_q(ns, "grace"))
        if grace is not None:
            pitch = _grace_pitch(note, ns, target_key)
            graces.add(lane, grace, pitch, measure.source_number)
            last_event = None
            continue
        graces.trailing_lane = None
        raw_duration = _duration_from_child(note, ns, divisions)
        inferred_tuplet = inferred_tuplets.get(note)
        duration = _event_duration(note, ns, divisions, inferred_tuplet)
        explicit_chord = note.find(_q(ns, "chord")) is not None
        target = (
            last_event
            if explicit_chord
            else _backup_chord_target(parsed_notes, note, ns, cursor, duration)
        )
        if target is not None and target.kind == "note":
            merge_chord_tone(note, ns, target_key, target)
            if not explicit_chord:
                clock.advance(raw_duration, duration)
            last_event = target
            continue

        event = _new_event(note, ns, target_key, measure, duration)
        graces.attach(lane, event)
        inferred = inferred_tuplet is not None
        read_note_marks(note, ns, event, measure, cursor, tuplets, inferred=inferred)
        apply_note_duration(note, ns, event, inferred_tuplet)
        read_note_lyrics(note, ns, event, measure, cursor)
        measure.events.append(event)
        parsed_notes.append((note, event))
        last_event = event
        clock.advance(raw_duration, event.duration)
    graces.finish(measure.source_number)
    _recover_unmarked_time_modified_tuplets(parsed_notes, ns, measure.source_number)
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
