"""还原表情文字、力度、踏板及演奏法记号的位置与作用范围。"""

from __future__ import annotations

import logging
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from fractions import Fraction

from ....models.score import Event, Measure, TextBlock
from ....utils.warnings import localized_warning
from ...notation.constants import DYNAMICS
from ...notation.performance_marks import canonical_mark_id
from ...xml_utils import _local_name, _q, _text
from .direction_labels import (
    _dynamic_text,
    _direction_symbol_text,
    _metronome_text,
    _octave_shift_text,
    _pedal_text,
    _structural_direction_text,
    _wedge_text,
)
from .sources import _note_provenance

logger = logging.getLogger(__name__)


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
        if block.direction_kind not in {"wedge", "octave-shift", "dynamics"}:
            continue
        voice = _text(direction.find(_q(ns, "voice")))
        if voice:
            block.direction_voice = voice
            if voice.isdecimal() and len(voice) < 10:
                block.direction_lane = int(voice)
        elements = direction.findall(
            _q(ns, "direction-type") + "/" + _q(ns, block.direction_kind)
        )
        for element in [direction, *elements]:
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
    context = _Direction(
        measure_number,
        start,
        direction.get("placement"),
        _text(direction.find(_q(ns, "staff"))),
    )
    for direction_type in direction.findall(_q(ns, "direction-type")):
        _direction_labels(direction_type, ns, context, blocks)

        _direction_spans(direction_type, ns, context, blocks)

        _direction_symbols(direction_type, ns, context, blocks)
    return blocks


@dataclass(frozen=True, slots=True)
class _Direction:
    number: str | int
    start: Fraction
    placement: str | None
    staff: str | None

    def block(
        self,
        text: str,
        kind: str,
        attributes: dict[str, str] | None = None,
        *,
        placement: str | None = None,
    ) -> TextBlock:
        return TextBlock(
            text=text,
            role="expression",
            measure_number=self.number,
            start=self.start,
            placement=placement or self.placement,
            staff=self.staff,
            direction_kind=kind,
            direction_attributes=attributes or {},
        )


def _notation_marks(element: ET.Element | None, ns: str) -> list[str]:
    if element is None:
        return []
    marks: list[str] = []
    section = _local_name(element.tag)
    for child in list(element):
        name = _local_name(child.tag)

        if section == "ornaments" and name == "wavy-line":
            continue
        _note_mark(child, ns, section, marks)
    return _canonical_names(marks)


def _is_dynamic_name(text: str) -> bool:
    return text in DYNAMICS


def _direction_labels(
    direction_type: ET.Element, ns: str, context: _Direction, blocks: list[TextBlock]
) -> None:
    for words in direction_type.findall(_q(ns, "words")):
        text = _text(words)
        if text:
            blocks.append(
                context.block(
                    text, "words", placement=words.get("placement") or context.placement
                )
            )

    for rehearsal in direction_type.findall(_q(ns, "rehearsal")):
        text = _text(rehearsal)
        if text:
            blocks.append(context.block(text, "rehearsal"))

    dynamics = direction_type.find(_q(ns, "dynamics"))
    dynamic = _dynamic_text(dynamics, ns)
    if dynamic:
        blocks.append(
            context.block(
                dynamic,
                "dynamics",
                placement=(dynamics.get("placement") if dynamics is not None else None)
                or context.placement,
            )
        )

    metronome = direction_type.find(_q(ns, "metronome"))
    metronome_text = _metronome_text(metronome, ns)
    if metronome_text:
        blocks.append(context.block(metronome_text, "metronome"))


def _direction_spans(
    direction_type: ET.Element, ns: str, context: _Direction, blocks: list[TextBlock]
) -> None:
    for wedge in direction_type.findall(_q(ns, "wedge")):
        wedge_text = _wedge_text(wedge.get("type")) or _structural_direction_text(
            "wedge", wedge.get("type")
        )
        blocks.append(context.block(wedge_text, "wedge", dict(wedge.attrib)))

    for pedal in direction_type.findall(_q(ns, "pedal")):
        pedal_text = _pedal_text(pedal.get("type")) or _structural_direction_text(
            "pedal", pedal.get("type")
        )
        blocks.append(context.block(pedal_text, "pedal", dict(pedal.attrib)))

    for octave_shift in direction_type.findall(_q(ns, "octave-shift")):
        shift_text = _octave_shift_text(
            octave_shift.get("type"), octave_shift.get("size")
        )
        shift_text = shift_text or _structural_direction_text(
            "octave-shift", octave_shift.get("type")
        )
        blocks.append(
            context.block(shift_text, "octave-shift", dict(octave_shift.attrib))
        )


def _direction_symbols(
    direction_type: ET.Element, ns: str, context: _Direction, blocks: list[TextBlock]
) -> None:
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
            blocks.append(context.block(text, name))


def _canonical_names(marks: list[str]) -> list[str]:
    result: list[str] = []
    for mark in marks:
        mark_id = canonical_mark_id(mark)
        resolved = mark_id or mark
        if resolved and resolved not in result:
            result.append(resolved)
    return result


def _note_mark(child: ET.Element, ns: str, section: str, marks: list[str]) -> None:
    name = _local_name(child.tag)
    text = _text(child)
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
