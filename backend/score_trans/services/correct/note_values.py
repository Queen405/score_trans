"""修正音高、符头、休止和附点时值。"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from copy import deepcopy
from fractions import Fraction

from .entity_service import CorrectableEntity
from .note_columns import _chord_notes, _Column
from .rhythm_timeline import (
    effective_divisions,
    nominal_duration,
    ratio_of,
    set_duration,
)
from .xml_locator import _ancestor, _q


def _sync_note_text_from(
    ns: str,
    note: ET.Element,
    source: ET.Element,
    tag: str,
    following_tags: set[str],
) -> None:
    """让 note 的某个文本子元素与 source 一致；source 没有时移除。"""
    value = source.findtext(_q(ns, tag))
    existing = note.find(_q(ns, tag))
    if value is None:
        if existing is not None:
            note.remove(existing)
        return
    if existing is None:
        existing = ET.Element(_q(ns, tag))
        _insert_note_child(note, ns, existing, following_tags)
    existing.text = value


def _pitch_key(ns: str, note: ET.Element) -> tuple[str, str, str] | None:
    pitch = note.find(_q(ns, "pitch"))
    if pitch is None:
        return None
    step = (pitch.findtext(_q(ns, "step")) or "").strip()
    octave = (pitch.findtext(_q(ns, "octave")) or "").strip()
    if not step or not octave:
        return None
    alter = (pitch.findtext(_q(ns, "alter")) or "0").strip() or "0"
    return step, octave, alter


def _same_pitch_in_column(
    root: ET.Element,
    ns: str,
    column: _Column,
    note: ET.Element,
) -> bool:
    target = _pitch_key(ns, note)
    if target is None:
        return False
    return any(
        _pitch_key(ns, member) == target
        for member in _chord_notes(root, ns, column.head)
    )


def _shift_diatonic_pitch(step: str, octave: int, delta: int) -> tuple[str, int]:
    steps = ("C", "D", "E", "F", "G", "A", "B")
    position = octave * 7 + steps.index(step.upper()) + delta
    target_octave, target_step = divmod(position, 7)
    return steps[target_step], target_octave


def _measure_divisions(root: ET.Element, ns: str, measure: ET.Element) -> int:
    return effective_divisions(root, ns, measure)


def _unique_note_id(root: ET.Element, glyph_id: str) -> str:
    base = f"st__n-{glyph_id.replace(':', '-')}"
    existing = {element.get("id") for element in root.iter() if element.get("id")}
    candidate = base
    suffix = 2
    while candidate in existing:
        candidate = f"{base}-{suffix}"
        suffix += 1
    return candidate


def _notehead_type(shape: str) -> str | None:
    if shape in {
        "NOTEHEAD_BLACK",
        "NOTEHEAD_BLACK_SMALL",
        "NOTEHEAD_CROSS",
        "NOTEHEAD_DIAMOND_FILLED",
        "NOTEHEAD_TRIANGLE_DOWN_FILLED",
        "NOTEHEAD_CIRCLE_X",
    }:
        return "quarter"
    if shape in {
        "NOTEHEAD_VOID",
        "NOTEHEAD_VOID_SMALL",
        "NOTEHEAD_CROSS_VOID",
        "NOTEHEAD_DIAMOND_VOID",
        "NOTEHEAD_TRIANGLE_DOWN_VOID",
        "NOTEHEAD_CIRCLE_X_VOID",
    }:
        return "half"
    if shape in {
        "WHOLE_NOTE",
        "WHOLE_NOTE_SMALL",
        "WHOLE_NOTE_CROSS",
        "WHOLE_NOTE_DIAMOND",
        "WHOLE_NOTE_TRIANGLE_DOWN",
        "WHOLE_NOTE_CIRCLE_X",
    }:
        return "whole"
    return None


def _sync_rhythm_from_leader(note: ET.Element, leader: ET.Element, ns: str) -> None:
    if note is leader:
        return
    for tag, successors in (
        (
            "duration",
            {
                "tie",
                "voice",
                "type",
                "dot",
                "time-modification",
                "stem",
                "staff",
                "notations",
            },
        ),
        (
            "type",
            {
                "dot",
                "accidental",
                "time-modification",
                "stem",
                "staff",
                "annotations",
                "notations",
            },
        ),
        ("dot", {"accidental", "time-modification", "stem", "staff", "notations"}),
        ("time-modification", {"stem", "notehead", "staff", "beam", "notations"}),
    ):
        for child in list(note.findall(_q(ns, tag))):
            note.remove(child)
        for child in leader.findall(_q(ns, tag)):
            _insert_note_child(note, ns, deepcopy(child), successors)


def _replace_note_type_and_duration(
    root: ET.Element,
    note: ET.Element,
    ns: str,
    current_type: str | None,
    selected_type: str,
) -> None:
    type_element = note.find(_q(ns, "type"))
    if type_element is None:
        type_element = ET.Element(_q(ns, "type"))
        _insert_note_child(
            note,
            ns,
            type_element,
            {
                "dot",
                "accidental",
                "time-modification",
                "stem",
                "notehead",
                "notehead-text",
                "staff",
                "beam",
                "notations",
                "lyric",
                "play",
                "listen",
            },
        )
    type_element.text = selected_type

    if note.find(_q(ns, "grace")) is not None or current_type == selected_type:
        return
    measure = _ancestor(root, note, _q(ns, "measure"))
    if measure is None:
        raise ValueError("无法定位待修正音符的小节")
    nominal = nominal_duration(note, ns)
    if nominal is None:
        raise ValueError(f"无法确定音符类型 {selected_type} 的时值")
    set_duration(
        note, ns, nominal * ratio_of(note, ns) * _measure_divisions(root, ns, measure)
    )


def _insert_note_child(
    note: ET.Element,
    ns: str,
    child: ET.Element,
    following_tags: set[str],
) -> None:
    """Insert a note child before the first schema-successor element."""
    successors = {_q(ns, tag) for tag in following_tags}
    index = next(
        (
            index
            for index, existing in enumerate(list(note))
            if existing.tag in successors
        ),
        len(note),
    )
    note.insert(index, child)


def _duration_value(note_type: str) -> Fraction:
    return {
        "whole": Fraction(4),
        "half": Fraction(2),
        "quarter": Fraction(1),
        "eighth": Fraction(1, 2),
        "16th": Fraction(1, 4),
        "32nd": Fraction(1, 8),
        "64th": Fraction(1, 16),
        "128th": Fraction(1, 32),
        "breve": Fraction(8),
        "long": Fraction(16),
    }[note_type]


def _rest_type(shape: str) -> str | None:
    name = shape.upper()
    for prefix, value in (
        ("ONE_128TH_REST", "128th"),
        ("ONE_64TH_REST", "64th"),
        ("ONE_32ND_REST", "32nd"),
        ("ONE_16TH_REST", "16th"),
        ("EIGHTH_REST", "eighth"),
        ("QUARTER_REST", "quarter"),
        ("HALF_REST", "half"),
        ("WHOLE_REST", "whole"),
        ("BREVE_REST", "breve"),
        ("LONG_REST", "long"),
        ("HW_REST", "half"),
    ):
        if name == prefix:
            return value
    return None


def _replace_rest_candidate(
    root: ET.Element,
    ns: str,
    target: ET.Element,
    entity: CorrectableEntity,
    selected_shape: str,
) -> None:
    note_type = _rest_type(selected_shape)
    if note_type is None:
        raise ValueError(f"暂不支持休止符候选：{selected_shape}")
    note = _ancestor(root, target, _q(ns, "note"))
    if note is None:
        raise ValueError(f"标记 {entity.source_id} 未定位到休止符")
    current_type = note.findtext(_q(ns, "type")) or _rest_type(entity.shape)
    rest = note.find(_q(ns, "rest"))
    if rest is None:
        rest = ET.Element(_q(ns, "rest"))
        note.insert(0, rest)
    if current_type != note_type:
        rest.attrib.pop("measure", None)
    _replace_note_type_and_duration(root, note, ns, current_type, note_type)


def _alter_values(shape: str) -> tuple[str, str] | None:
    return {
        "SHARP": ("1", "sharp"),
        "FLAT": ("-1", "flat"),
        "NATURAL": ("0", "natural"),
        "DOUBLE_SHARP": ("2", "double-sharp"),
        "DOUBLE_FLAT": ("-2", "flat-flat"),
        "QUARTER_SHARP": ("0.5", "quarter-sharp"),
        "QUARTER_FLAT": ("-0.5", "quarter-flat"),
        "THREE_QUARTERS_SHARP": ("1.5", "three-quarters-sharp"),
        "THREE_QUARTERS_FLAT": ("-1.5", "three-quarters-flat"),
    }.get(shape)


def _replace_alter_candidate(
    root: ET.Element,
    ns: str,
    target: ET.Element,
    entity: CorrectableEntity,
    selected_shape: str,
) -> None:
    values = _alter_values(selected_shape)
    if values is None:
        raise ValueError(f"暂不支持变音记号候选：{selected_shape}")
    note = _ancestor(root, target, _q(ns, "note"))
    if note is None:
        raise ValueError(f"标记 {entity.source_id} 未定位到音符")
    pitch = note.find(_q(ns, "pitch"))
    if pitch is None:
        raise ValueError(f"标记 {entity.source_id} 对应的音符没有音高")
    alter = pitch.find(_q(ns, "alter"))
    if alter is None:
        alter = ET.Element(_q(ns, "alter"))
        octave = pitch.find(_q(ns, "octave"))
        pitch.insert(
            list(pitch).index(octave) if octave is not None else len(pitch), alter
        )
    alter.text = values[0]
    accidental = note.find(_q(ns, "accidental"))
    if accidental is None:
        accidental = ET.Element(_q(ns, "accidental"))
        _insert_note_child(
            note,
            ns,
            accidental,
            {
                "time-modification",
                "stem",
                "notehead",
                "notehead-text",
                "staff",
                "beam",
                "notations",
                "lyric",
                "play",
                "listen",
            },
        )
    accidental.text = values[1]


def _musicxml_notehead_style(shape: str) -> str:
    if "DIAMOND" in shape:
        return "diamond"
    if "CROSS" in shape or "CIRCLE_X" in shape:
        return "x"
    if "TRIANGLE_DOWN" in shape:
        return "triangle-down"
    return "normal"
