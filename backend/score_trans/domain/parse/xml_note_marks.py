"""解析普通音符与和弦附属音的记号。附属音只扩充主音的音高、符杠和来源。"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from fractions import Fraction

from ...models.score import (
    Event,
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
    _read_arpeggio,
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
        notations = note.find(_q(ns, "notations"))
        if notations is not None:
            _read_arpeggio(last_event, notations, ns)
            last_event.slur_start = last_event.slur_start or any(
                slur.get("type") == "start"
                for slur in notations.findall(_q(ns, "slur"))
            )
            last_event.slur_stop = last_event.slur_stop or any(
                slur.get("type") == "stop" for slur in notations.findall(_q(ns, "slur"))
            )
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
    tuplets.apply(event, note, ns, measure.source_number)
    if notations is not None:
        event.slur_start = any(
            slur.get("type") == "start" for slur in notations.findall(_q(ns, "slur"))
        )
        event.slur_stop = any(
            slur.get("type") == "stop" for slur in notations.findall(_q(ns, "slur"))
        )
        event.slide_start = any(
            slide.get("type") == "start" for slide in notations.findall(_q(ns, "slide"))
        )
        event.slide_stop = any(
            slide.get("type") == "stop" for slide in notations.findall(_q(ns, "slide"))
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
