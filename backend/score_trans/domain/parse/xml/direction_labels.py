from __future__ import annotations
import xml.etree.ElementTree as ET
from ...notation.constants import (
    MUSICXML_METRONOME_UNIT_TO_SYMBOL,
)
from ...xml_utils import (
    _local_name,
    _q,
    _text,
)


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
