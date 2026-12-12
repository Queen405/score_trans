"""转换实际音高、书写变音与精确时值。"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from fractions import Fraction

from ...models.score import (
    JianpuPitch,
)
from ..constants import (
    MICROTONAL_TOKEN_TO_ALTER,
    MUSICXML_ACCIDENTAL_TO_TOKEN,
    STEP_TO_SEMITONE,
)
from ..pitch_spelling import written_pitch_to_jianpu
from ..xml_utils import (
    _q,
    _text,
)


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


def _musicxml_note_type_duration(note: ET.Element, ns: str) -> Fraction | None:
    note_type = (_text(note.find(_q(ns, "type"))) or "").casefold()
    base = {
        "maxima": Fraction(32, 1),
        "long": Fraction(16, 1),
        "breve": Fraction(8, 1),
        "whole": Fraction(4, 1),
        "half": Fraction(2, 1),
        "quarter": Fraction(1, 1),
        "eighth": Fraction(1, 2),
        "16th": Fraction(1, 4),
        "32nd": Fraction(1, 8),
        "64th": Fraction(1, 16),
        "128th": Fraction(1, 32),
        "256th": Fraction(1, 64),
    }.get(note_type)
    if base is None:
        return None
    dot_count = len(note.findall(_q(ns, "dot")))
    return base * (2 - Fraction(1, 2**dot_count)) if dot_count else base


def _accidental_token(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = value.strip().lower().replace("_", "-").replace(" ", "-")
    return MUSICXML_ACCIDENTAL_TO_TOKEN.get(normalized)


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
