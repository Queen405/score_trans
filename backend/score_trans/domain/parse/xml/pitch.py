"""转换实际音高、书写变音与精确时值。"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from fractions import Fraction
from typing import TYPE_CHECKING

from ....models.score import (
    JianpuPitch,
)
from ...notation.constants import (
    MICROTONAL_TOKEN_TO_ALTER,
    MUSICXML_ACCIDENTAL_TO_TOKEN,
    STEP_TO_SEMITONE,
)
from ...notation.pitch_spelling import written_pitch_to_jianpu
from ...xml_utils import (
    _q,
    _text,
)
from .grace import Lane
from .sources import _first_source, _note_provenance

if TYPE_CHECKING:
    from .events import _MeasureReader


def _note_pitch(note: ET.Element, ns: str, target_key: str) -> JianpuPitch | None:
    pitch = note.find(_q(ns, "pitch"))
    if pitch is None:
        return None
    step = _text(pitch.find(_q(ns, "step"))) or "C"
    alter = Fraction(_text(pitch.find(_q(ns, "alter"))) or "0")
    octave = int(_text(pitch.find(_q(ns, "octave"))) or "4")
    accidental_text = _accidental_token(_text(note.find(_q(ns, "accidental"))))
    midi = (octave + 1) * 12 + STEP_TO_SEMITONE[step] + alter
    degree, accidental, octave_shift = written_pitch_to_jianpu(
        step, alter, octave, target_key
    )
    return JianpuPitch(
        degree=degree,
        octave=octave_shift,
        accidental=accidental,
        midi=midi,
        step=step,
        alter=alter,
        accidental_text=_matching_accidental_text(
            accidental_text,
            alter,
            accidental,
        ),
    )


def _duration_from_child(element: ET.Element, ns: str, divisions: int) -> Fraction:
    return Fraction(int(_text(element.find(_q(ns, "duration"))) or 0), divisions)


def _accidental_token(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = value.strip().lower().replace("_", "-").replace(" ", "-")
    return MUSICXML_ACCIDENTAL_TO_TOKEN.get(normalized)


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


def _read_note(reader: _MeasureReader, note: ET.Element) -> None:
    lane = _note_lane(note, reader.ns)
    grace = note.find(_q(reader.ns, "grace"))
    if grace is not None:
        pitch = _grace_pitch(note, reader.ns, reader.measure.target_key)
        reader.graces.add(lane, grace, pitch, reader.measure.source_number)
        reader.last_event = None
        return
    reader._timed_note(note, lane)
    reader.saw_note = True


def _matching_accidental_text(
    value: str | None,
    written_alter: Fraction,
    accidental: Fraction,
) -> str | None:
    if value is None:
        return None
    token_value = {
        "bb": Fraction(-2, 1),
        "b": Fraction(-1, 1),
        "n": Fraction(0, 1),
        "#": Fraction(1, 1),
        "x": Fraction(2, 1),
        **MICROTONAL_TOKEN_TO_ALTER,
    }.get(value)
    if token_value != written_alter:
        return None
    if token_value == accidental:
        return value
    if value == "n":
        return value
    return {
        Fraction(-2, 1): "bb",
        Fraction(-3, 2): "tqf",
        Fraction(-1, 1): "b",
        Fraction(-1, 2): "qf",
        Fraction(0, 1): "",
        Fraction(1, 2): "qs",
        Fraction(1, 1): "#",
        Fraction(3, 2): "tqs",
        Fraction(2, 1): "x",
    }.get(accidental)
