"""按 divisions 还原音符起拍。和弦共用起拍，backup 和 forward 移动当前游标。"""

from __future__ import annotations

import logging
import xml.etree.ElementTree as ET
from fractions import Fraction

from ...models.score import (
    Event,
    JianpuPitch,
    Measure,
    TextBlock,
    TupletSpan,
)
from ..jianpu_tokens import is_notatable_duration
from ..performance_marks import normalize_event_marks
from ..xml_utils import (
    _local_name,
    _q,
    _text,
)
from .xml_directions import (
    _direction_text_blocks,
    _dynamic_text,
    _is_dynamic_name,
    _notation_marks,
    _pending_dynamic_for_event,
    _read_arpeggio,
)
from .xml_pitch import _duration_from_child, _musicxml_note_type_duration, _note_pitch
from .xml_sources import _first_source, _merge_event_provenance, _note_provenance
from .xml_structure import _is_yes
from .xml_tuplets import (
    _apply_tuplet_notations,
    _infer_unmarked_sextuplets,
    _read_beams,
    _recover_unmarked_time_modified_tuplets,
)

logger = logging.getLogger(__name__)


def _read_measure_events(
    xml_measure: ET.Element,
    ns: str,
    divisions: int,
    target_key: str,
    measure: Measure,
    active_tuplets: list[tuple[str, str]],
) -> None:
    last_event: Event | None = None
    cursor = Fraction(0, 1)
    raw_cursor = Fraction(0, 1)
    # (raw start, raw end, normalized start, normalized end)
    time_map: list[tuple[Fraction, Fraction, Fraction, Fraction]] = []

    def normalized_time(raw_position: Fraction) -> Fraction:
        for raw_start, raw_end, normal_start, normal_end in time_map:
            if raw_position == raw_start:
                return normal_start
            if raw_position == raw_end:
                return normal_end
            if raw_start < raw_position < raw_end:
                ratio = (raw_position - raw_start) / (raw_end - raw_start)
                return normal_start + ratio * (normal_end - normal_start)
        return raw_position

    pending_dynamics: list[tuple[Fraction, str]] = []
    parsed_notes: list[tuple[ET.Element, Event]] = []
    pending_grace: dict[tuple[str, str], list[JianpuPitch]] = {}
    last_principal: dict[tuple[str, str], Event] = {}
    last_grace_lane: tuple[str, str] | None = None
    last_grace_after = False
    seen_note_ids: set[str] = set()
    inferred_tuplets = _infer_unmarked_sextuplets(
        xml_measure,
        ns,
        divisions,
        measure.beats_per_measure,
        measure.beat_type,
    )
    for child in list(xml_measure):
        tag = _local_name(child.tag)
        if tag == "backup":
            duration = _duration_from_child(child, ns, divisions)
            raw_cursor = max(Fraction(0, 1), raw_cursor - duration)
            cursor = normalized_time(raw_cursor)
            last_event = None
            last_grace_lane = None
            continue
        if tag == "forward":
            raw_cursor += _duration_from_child(child, ns, divisions)
            cursor = normalized_time(raw_cursor)
            last_event = None
            last_grace_lane = None
            continue
        if tag == "direction":
            blocks = _direction_text_blocks(
                child, ns, measure.display_measure_number, cursor
            )
            measure.text_blocks.extend(blocks)
            pending_dynamics.extend(
                (cursor, block.text.strip())
                for block in blocks
                if block.text and _is_dynamic_name(block.text.strip())
            )
            continue
        if tag != "note":
            continue

        note = child
        note_id = (note.get("id") or "").strip()
        if note_id:
            if note_id in seen_note_ids:
                continue
            seen_note_ids.add(note_id)
        lane = (
            _text(note.find(_q(ns, "staff"))) or "1",
            _text(note.find(_q(ns, "voice"))) or "1",
        )
        grace = note.find(_q(ns, "grace"))
        if grace is not None:
            pitch = _note_pitch(note, ns, target_key)
            after = grace.get("steal-time-previous") is not None or (
                grace.get("steal-time-following") is None
                and last_grace_lane == lane
                and last_grace_after
            )
            last_grace_lane, last_grace_after = lane, after
            if pitch is not None:
                if after:
                    host = last_principal.get(lane)
                    if host is not None:
                        host.grace_after.append(pitch)
                    else:
                        logger.warning(
                            "小节 %s 后倚音缺少同声线主音", measure.source_number
                        )
                else:
                    pending_grace.setdefault(lane, []).append(pitch)
            # Grace notes never advance the ordinary voice cursor.
            last_event = None
            continue
        last_grace_lane = None
        raw_duration = _duration_from_child(note, ns, divisions)
        raw_start = raw_cursor
        normal_start = cursor
        inferred_tuplet = inferred_tuplets.get(note)
        duration = (
            inferred_tuplet.duration
            if inferred_tuplet is not None
            else Fraction(
                int(_text(note.find(_q(ns, "duration"))) or 0),
                divisions,
            )
        )
        if duration <= 0:
            duration = Fraction(1, 1)

        if (
            note.find(_q(ns, "chord")) is not None
            and last_event is not None
            and last_event.kind == "note"
        ):
            pitch = _note_pitch(note, ns, target_key)
            if pitch:
                provenance = _note_provenance(note)
                pitch.source_id = _first_source(provenance, "note")
                pitch.accidental_source_id = _first_source(provenance, "accidental")
                last_event.pitches.append(pitch)
                last_event.pitches.sort(key=lambda value: value.rank, reverse=True)
                for beam in _read_beams(note, ns):
                    if not any(
                        existing.number == beam.number
                        and existing.status == beam.status
                        for existing in last_event.beams
                    ):
                        last_event.beams.append(beam)
                notations = note.find(_q(ns, "notations"))
                if notations is not None:
                    _read_arpeggio(last_event, notations, ns)
                    last_event.slur_start = last_event.slur_start or any(
                        slur.get("type") == "start"
                        for slur in notations.findall(_q(ns, "slur"))
                    )
                    last_event.slur_stop = last_event.slur_stop or any(
                        slur.get("type") == "stop"
                        for slur in notations.findall(_q(ns, "slur"))
                    )
                _merge_event_provenance(last_event, provenance)
            continue

        rest_element = note.find(_q(ns, "rest"))
        if rest_element is not None:
            measure_rest = _is_yes(rest_element.get("measure"))
            if measure_rest:
                if duration != measure.duration:
                    logger.warning(
                        "整小节休止符原始时长 %s 与小节 %s 不一致，按当前拍号规范化",
                        duration,
                        measure.duration,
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
            event = Event(
                kind="note", duration=duration, pitches=[pitch] if pitch else []
            )
        if event.kind == "note":
            event.grace_before.extend(pending_grace.pop(lane, []))
            last_principal[lane] = event
        provenance = _note_provenance(note)
        if event.kind == "note" and event.pitches:
            event.pitches[0].source_id = _first_source(provenance, "note")
            event.pitches[0].accidental_source_id = _first_source(
                provenance, "accidental"
            )
        _merge_event_provenance(event, provenance)
        event.dotted = (
            0 if inferred_tuplet is not None else len(note.findall(_q(ns, "dot")))
        )
        event.tie_start = any(
            tie.get("type") == "start" for tie in note.findall(_q(ns, "tie"))
        )
        event.tie_stop = any(
            tie.get("type") == "stop" for tie in note.findall(_q(ns, "tie"))
        )
        event.beams = _read_beams(note, ns)
        event.voice = _text(note.find(_q(ns, "voice")))
        event.staff = _text(note.find(_q(ns, "staff")))
        event.start = cursor
        notations = note.find(_q(ns, "notations"))
        _apply_tuplet_notations(
            event,
            notations,
            ns,
            measure.source_number,
            cursor,
            active_tuplets,
        )
        if notations is not None:
            event.slur_start = any(
                slur.get("type") == "start"
                for slur in notations.findall(_q(ns, "slur"))
            )
            event.slur_stop = any(
                slur.get("type") == "stop" for slur in notations.findall(_q(ns, "slur"))
            )
            event.slide_start = any(
                slide.get("type") == "start"
                for slide in notations.findall(_q(ns, "slide"))
            )
            event.slide_stop = any(
                slide.get("type") == "stop"
                for slide in notations.findall(_q(ns, "slide"))
            )
            event.articulations = _notation_marks(
                notations.find(_q(ns, "articulations")), ns
            )
            if notations.find(_q(ns, "fermata")) is not None:
                event.articulations.insert(0, "fermata")
            event.articulation = event.articulations[0] if event.articulations else None
            event.ornaments = _notation_marks(notations.find(_q(ns, "ornaments")), ns)
            event.technical = _notation_marks(notations.find(_q(ns, "technical")), ns)
            _read_arpeggio(event, notations, ns)
            wavy_lines = notations.findall(f".//{_q(ns, 'wavy-line')}")
            event.trill_start = any(line.get("type") == "start" for line in wavy_lines)
            event.trill_stop = any(line.get("type") == "stop" for line in wavy_lines)
            if event.trill_start and "trill-mark" not in event.ornaments:
                event.ornaments.append("trill-mark")
            event.dynamic = _dynamic_text(notations.find(_q(ns, "dynamics")), ns)
            normalize_event_marks(event)
        time_modification = note.find(_q(ns, "time-modification"))
        if time_modification is not None:
            actual_notes = _text(time_modification.find(_q(ns, "actual-notes")))
            if actual_notes and actual_notes.isdigit():
                event.tuplet_count = int(actual_notes)
            normal_notes = _text(time_modification.find(_q(ns, "normal-notes")))
            if normal_notes and normal_notes.isdigit():
                event.tuplet_normal_count = int(normal_notes)
            notated_duration = _musicxml_note_type_duration(note, ns)
            if (
                event.tuplet_count
                and event.tuplet_normal_count
                and notated_duration is not None
                and event.duration == notated_duration
            ):
                duration = notated_duration * Fraction(
                    event.tuplet_normal_count,
                    event.tuplet_count,
                )
                event.duration = duration
        if inferred_tuplet is not None:
            event.tuplet_id = inferred_tuplet.group_id
            event.tuplet_count = inferred_tuplet.count
            event.tuplet_normal_count = inferred_tuplet.normal_count
            event.tuplet_index = inferred_tuplet.index
            event.tuplet_start = inferred_tuplet.index == 0
            event.tuplet_stop = inferred_tuplet.index == inferred_tuplet.count - 1
            event.tuplet_spans = [
                TupletSpan(
                    id=inferred_tuplet.group_id,
                    start=event.tuplet_start,
                    stop=event.tuplet_stop,
                )
            ]
        if (
            event.tuplet_count
            and event.tuplet_normal_count
            and event.tuplet_count != event.tuplet_normal_count
            and event.duration > 0
        ):
            notated_if_sounded = event.duration * Fraction(
                event.tuplet_count, event.tuplet_normal_count
            )
            if not is_notatable_duration(notated_if_sounded) and is_notatable_duration(
                event.duration
            ):
                duration = event.duration * Fraction(
                    event.tuplet_normal_count, event.tuplet_count
                )
                event.duration = duration
        dynamic = _pending_dynamic_for_event(pending_dynamics, cursor)
        if dynamic is not None:
            pending_dynamics = [
                pending for pending in pending_dynamics if pending[0] > cursor
            ]
            if event.dynamic is None:
                event.dynamic = dynamic
        for lyric_index, lyric in enumerate(note.findall(_q(ns, "lyric")), start=1):
            lyric_text = "".join(
                _text(child) for child in lyric.findall(_q(ns, "text"))
            ).strip()
            if not lyric_text:
                continue
            if event.kind != "note":
                continue
            number = lyric.get("number")
            try:
                verse = int(number) if number else lyric_index
            except ValueError:
                verse = lyric_index
            event.lyrics[verse] = lyric_text
            if verse == 1:
                event.lyric = lyric_text
            measure.text_blocks.append(
                TextBlock(
                    text=lyric_text,
                    role="lyric",
                    measure_number=measure.display_measure_number,
                    start=cursor,
                    placement="below",
                    lyric_verse=verse,
                    duration=duration,
                )
            )
        measure.events.append(event)
        parsed_notes.append((note, event))
        last_event = event
        raw_end = raw_start + raw_duration
        normal_end = cursor + duration
        if raw_end > raw_start:
            time_map.append((raw_start, raw_end, normal_start, normal_end))
        raw_cursor = raw_end
        cursor = normal_end
    # Unqualified grace at the end of a lane is conventionally trailing.
    # Never borrow a host from another voice or staff.
    for lane, pitches in pending_grace.items():
        host = last_principal.get(lane)
        if host is not None:
            host.grace_after.extend(pitches)
        else:
            logger.warning("小节 %s 倚音缺少同声线主音", measure.source_number)
    _recover_unmarked_time_modified_tuplets(
        parsed_notes,
        ns,
        measure.source_number,
    )
