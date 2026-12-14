"""解析普通音符与和弦附属音的记号。和弦共享演奏标记，延音按音高记录。"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from fractions import Fraction

from ...models.score import (
    Event,
    JianpuPitch,
    Measure,
    TextBlock,
)
from ..performance_marks import normalize_event_marks
from ..xml_utils import (
    _q,
    _text,
)
from .xml_directions import (
    _dynamic_text,
    _notation_marks,
)
from .xml_pitch import _note_pitch
from .xml_sources import _first_source, _merge_event_provenance, _note_provenance
from .xml_tuplet_spans import TupletState
from .xml_tuplets import _read_beams


def merge_chord_tone(
    note: ET.Element, ns: str, target_key: str, last_event: Event
) -> None:
    pitch = _note_pitch(note, ns, target_key)
    if pitch:
        provenance = _note_provenance(note)
        pitch.source_id = _first_source(provenance, "note")
        pitch.accidental_source_id = _first_source(provenance, "accidental")
        last_event.pitches.append(pitch)
        last_event.pitches.sort(key=lambda value: value.rank, reverse=True)
        for beam in _read_beams(note, ns):
            if not any(
                existing.number == beam.number and existing.status == beam.status
                for existing in last_event.beams
            ):
                last_event.beams.append(beam)
        _read_ties(note, ns, pitch)
        _merge_notations(last_event, note, ns)
        _merge_event_provenance(last_event, provenance)


def read_note_marks(
    note: ET.Element,
    ns: str,
    event: Event,
    measure: Measure,
    cursor: Fraction,
    tuplets: TupletState,
    *,
    inferred: bool,
) -> None:
    provenance = _note_provenance(note)
    if event.kind == "note" and event.pitches:
        event.pitches[0].source_id = _first_source(provenance, "note")
        event.pitches[0].accidental_source_id = _first_source(provenance, "accidental")
    _merge_event_provenance(event, provenance)
    event.dotted = 0 if inferred else len(note.findall(_q(ns, "dot")))
    if event.pitches:
        _read_ties(note, ns, event.pitches[0])
        event.tie_start = event.pitches[0].tie_start
        event.tie_stop = event.pitches[0].tie_stop
    event.beams = _read_beams(note, ns)
    event.voice = _text(note.find(_q(ns, "voice")))
    event.staff = _text(note.find(_q(ns, "staff")))
    event.start = cursor
    tuplets.apply(event, note, ns, measure.source_number)
    _merge_notations(event, note, ns)


def _read_ties(note: ET.Element, ns: str, pitch: JianpuPitch) -> None:
    ties = note.findall(_q(ns, "tie")) + note.findall(
        f"{_q(ns, 'notations')}/{_q(ns, 'tied')}"
    )
    kinds = {tie.get("type") for tie in ties}
    pitch.tie_start = bool(kinds & {"start", "continue"})
    pitch.tie_stop = bool(kinds & {"stop", "continue"})


def _merge_notations(event: Event, note: ET.Element, ns: str) -> None:
    for notations in note.findall(_q(ns, "notations")):
        _merge_arcs(event, notations, ns)
        event.articulations += _notation_marks(
            notations.find(_q(ns, "articulations")), ns
        )
        if notations.find(_q(ns, "fermata")) is not None:
            event.articulations.insert(0, "fermata")
        event.articulation = event.articulations[0] if event.articulations else None
        event.ornaments += _notation_marks(notations.find(_q(ns, "ornaments")), ns)
        event.technical += _notation_marks(notations.find(_q(ns, "technical")), ns)
        _read_arpeggio(event, notations, ns)
        wavy_lines = notations.findall(f".//{_q(ns, 'wavy-line')}")
        event.trill_start |= any(line.get("type") == "start" for line in wavy_lines)
        event.trill_stop |= any(line.get("type") == "stop" for line in wavy_lines)
        if event.trill_start and "trill-mark" not in event.ornaments:
            event.ornaments.append("trill-mark")
        event.dynamic = event.dynamic or _dynamic_text(
            notations.find(_q(ns, "dynamics")), ns
        )
        normalize_event_marks(event)


def read_note_lyrics(
    note: ET.Element, ns: str, event: Event, measure: Measure, cursor: Fraction
) -> None:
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
        if _text(lyric.find(_q(ns, "syllabic"))) in {"begin", "middle"}:
            lyric_text = lyric_text.rstrip("-") + "-"
        event.lyrics[verse] = lyric_text
        if verse == 1:
            event.lyric = lyric_text
        measure.text_blocks.append(
            TextBlock(
                text=lyric_text,
                role="lyric",
                measure_number=measure.display_number,
                start=cursor,
                placement="below",
                lyric_verse=verse,
                duration=event.duration,
            )
        )


def _merge_arcs(event: Event, notations: ET.Element, ns: str) -> None:
    for slur in notations.findall(_q(ns, "slur")):
        if slur.get("type") == "start":
            event.slur_start = True
            event.slur_open_id = slur.get("number", "1")
        elif slur.get("type") == "stop":
            event.slur_stop = True
            event.slur_close_id = slur.get("number", "1")
    for slide in notations.findall(_q(ns, "slide")):
        event.slide_start |= slide.get("type") == "start"
        event.slide_stop |= slide.get("type") == "stop"


def _read_arpeggio(event: Event, notations: ET.Element, ns: str) -> None:
    for element in notations.findall(_q(ns, "arpeggiate")):
        if any(
            mark in event.technical
            for mark in ("ascending-arpeggio", "reverse-arpeggio")
        ):
            return
        mark = {"up": "ascending-arpeggio", "down": "reverse-arpeggio"}.get(
            element.get("direction", ""), "arpeggio"
        )
        if "arpeggio" in event.technical:
            if mark != "arpeggio":
                event.technical[event.technical.index("arpeggio")] = mark
        else:
            event.technical.append(mark)
