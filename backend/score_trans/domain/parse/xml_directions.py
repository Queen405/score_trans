"""还原表情文字、力度、踏板及演奏法记号的位置与作用范围。"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from fractions import Fraction

from ...models.score import (
    Event,
    TextBlock,
)
from .xml_sources import _note_provenance
from ..constants import (
    DYNAMICS,
    MUSICXML_METRONOME_UNIT_TO_SYMBOL,
)
from ..performance_marks import canonical_mark_id
from ..xml_utils import (
    _local_name,
    _q,
    _text,
)


def _timed_direction_blocks(
    direction: ET.Element,
    ns: str,
    measure_number: str | int,
    start: Fraction,
    divisions: int = 1,
) -> list[TextBlock]:
    offset = _text(direction.find(_q(ns, "offset"))) or "0"
    time = max(Fraction(), start + Fraction(offset) / divisions)
    blocks = _direction_text_blocks(direction, ns, measure_number, time)
    for block in blocks:
        if block.direction_kind in {"wedge", "octave-shift"}:
            voice = _text(direction.find(_q(ns, "voice")))
            if voice:
                block.direction_voice = voice
                if voice.isdecimal() and len(voice) < 10:
                    block.direction_lane = int(voice)
            for element in (
                direction,
                *direction.findall(
                    _q(ns, "direction-type") + "/" + _q(ns, block.direction_kind)
                ),
            ):
                for ids in _note_provenance(element).values():
                    block.direction_sources.extend(
                        x for x in ids if x not in block.direction_sources
                    )
    return blocks


def _direction_text_blocks(
    direction: ET.Element,
    ns: str,
    measure_number: str | int,
    start: Fraction,
) -> list[TextBlock]:
    blocks: list[TextBlock] = []
    placement = direction.get("placement")
    staff = _text(direction.find(_q(ns, "staff")))
    for direction_type in direction.findall(_q(ns, "direction-type")):
        for words in direction_type.findall(_q(ns, "words")):
            text = _text(words)
            if text:
                blocks.append(
                    _measure_text_block(
                        text,
                        measure_number,
                        start,
                        words.get("placement") or placement,
                        staff,
                        "words",
                    )
                )

        for rehearsal in direction_type.findall(_q(ns, "rehearsal")):
            text = _text(rehearsal)
            if text:
                blocks.append(
                    _measure_text_block(
                        text,
                        measure_number,
                        start,
                        placement,
                        staff,
                        "rehearsal",
                    )
                )

        dynamics = direction_type.find(_q(ns, "dynamics"))
        dynamic = _dynamic_text(dynamics, ns)
        if dynamic:
            blocks.append(
                _measure_text_block(
                    dynamic,
                    measure_number,
                    start,
                    (dynamics.get("placement") if dynamics is not None else None)
                    or placement,
                    staff,
                    "dynamics",
                )
            )

        metronome = direction_type.find(_q(ns, "metronome"))
        metronome_text = _metronome_text(metronome, ns)
        if metronome_text:
            blocks.append(
                _measure_text_block(
                    metronome_text,
                    measure_number,
                    start,
                    placement,
                    staff,
                    "metronome",
                )
            )

        for wedge in direction_type.findall(_q(ns, "wedge")):
            wedge_text = _wedge_text(wedge.get("type")) or _structural_direction_text(
                "wedge", wedge.get("type")
            )
            blocks.append(
                _measure_text_block(
                    wedge_text,
                    measure_number,
                    start,
                    placement,
                    staff,
                    "wedge",
                    dict(wedge.attrib),
                )
            )

        for pedal in direction_type.findall(_q(ns, "pedal")):
            pedal_text = _pedal_text(pedal.get("type")) or _structural_direction_text(
                "pedal", pedal.get("type")
            )
            blocks.append(
                _measure_text_block(
                    pedal_text,
                    measure_number,
                    start,
                    placement,
                    staff,
                    "pedal",
                    dict(pedal.attrib),
                )
            )

        for octave_shift in direction_type.findall(_q(ns, "octave-shift")):
            shift_text = _octave_shift_text(
                octave_shift.get("type"), octave_shift.get("size")
            )
            shift_text = shift_text or _structural_direction_text(
                "octave-shift", octave_shift.get("type")
            )
            blocks.append(
                _measure_text_block(
                    shift_text,
                    measure_number,
                    start,
                    placement,
                    staff,
                    "octave-shift",
                    dict(octave_shift.attrib),
                )
            )

        for child in list(direction_type):
            name = _local_name(child.tag)
            if name in {
                "words",
                "rehearsal",
                "dynamics",
                "metronome",
                "wedge",
                "pedal",
                "octave-shift",
            }:
                continue
            text = _text(child) or _direction_symbol_text(name)
            if text:
                blocks.append(
                    _measure_text_block(
                        text, measure_number, start, placement, staff, name
                    )
                )
    return blocks


def _measure_text_block(
    text: str,
    measure_number: str | int,
    start: Fraction,
    placement: str | None,
    staff: str | None,
    direction_kind: str | None = None,
    direction_attributes: dict[str, str] | None = None,
) -> TextBlock:
    return TextBlock(
        text=text,
        role="expression",
        measure_number=measure_number,
        start=start,
        placement=placement,
        staff=staff,
        direction_kind=direction_kind,
        direction_attributes=direction_attributes or {},
    )


def _pending_dynamic_for_event(
    pending_dynamics: list[tuple[Fraction, str]], cursor: Fraction
) -> str | None:
    eligible = [
        (start, index, dynamic)
        for index, (start, dynamic) in enumerate(pending_dynamics)
        if start <= cursor
    ]
    if not eligible:
        return None
    return max(eligible, key=lambda item: (item[0], item[1]))[2]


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


def _notation_marks(element: ET.Element | None, ns: str) -> list[str]:
    if element is None:
        return []
    marks: list[str] = []
    section = _local_name(element.tag)
    for child in list(element):
        name = _local_name(child.tag)
        text = _text(child)
        if section == "ornaments" and name == "wavy-line":
            continue
        if section == "technical" and name == "harmonic":
            if child.find(_q(ns, "artificial")) is not None:
                marks.append("artificial-harmonic")
            else:
                marks.append("natural-harmonic")
        elif text and name == "fingering" and text.strip() in {"1", "2", "3", "4"}:
            marks.append(f"fingering-{text.strip()}")
        elif text and (
            name in {"string", "fret"}
            or name in {"other-technical", "other-ornament", "other-articulation"}
        ):
            marks.append(text)
        else:
            marks.append(name)
    result: list[str] = []
    for mark in marks:
        mark_id = canonical_mark_id(mark)
        resolved = mark_id or mark
        if resolved and resolved not in result:
            result.append(resolved)
    return result


def _dynamic_text(dynamics: ET.Element | None, ns: str) -> str | None:
    if dynamics is None or len(dynamics) == 0:
        return None
    child = dynamics[0]
    text = _text(child)
    if text:
        return text
    return (
        _local_name(child.tag).removeprefix(f"{{{ns}}}")
        if ns
        else _local_name(child.tag)
    )


def _metronome_text(metronome: ET.Element | None, ns: str) -> str | None:
    if metronome is None:
        return None
    unit = _text(metronome.find(_q(ns, "beat-unit")))
    per_minute = _text(metronome.find(_q(ns, "per-minute")))
    if unit and per_minute:
        symbol = MUSICXML_METRONOME_UNIT_TO_SYMBOL.get(unit, unit)
        dots = "." * len(metronome.findall(_q(ns, "beat-unit-dot")))
        return f"{symbol}{dots}={per_minute}"
    return _text(metronome)


def _wedge_text(kind: str | None) -> str | None:
    if kind == "crescendo":
        return "cresc."
    if kind == "diminuendo":
        return "dim."
    if kind == "stop":
        return "wedge stop"
    return None


def _pedal_text(kind: str | None) -> str | None:
    if kind == "start":
        return "Ped."
    if kind in {"stop", "discontinue"}:
        return "*"
    if kind == "change":
        return "Ped."
    return None


def _octave_shift_text(kind: str | None, size: str | None) -> str | None:
    if kind == "stop":
        return "loco"
    if kind in {"up", "down"}:
        interval = size or "8"
        return f"{interval}va" if kind == "up" else f"{interval}vb"
    return None


def _structural_direction_text(name: str, kind: str | None) -> str:
    return f"{name} {kind}" if kind else name


def _direction_symbol_text(name: str) -> str | None:
    if name in {"segno", "coda", "dacapo", "dalsegno", "tocoda", "fine"}:
        return name
    return None


def _is_dynamic_name(text: str) -> bool:
    return text in DYNAMICS
