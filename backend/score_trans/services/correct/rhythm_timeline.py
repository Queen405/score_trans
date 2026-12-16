"""Repair MusicXML cursor movement after local rhythm edits.

All positions are Fractions in the measure's original divisions. Only touched
measures are rewritten; independent voice/staff lanes keep their source onset.
"""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from fractions import Fraction
from decimal import Decimal
from math import lcm
from collections.abc import Iterator
import xml.etree.ElementTree as ET

from ...domain.score.rhythm_alignment import Column, MeasureSnapshot, align_columns
from ...domain.score.rhythm_cursor import read_columns, restore_cursor
from ...domain.xml_utils import _local_name as local, _q as q
from ...models.score import DocumentState

_ACTIVE_DIVISIONS: ContextVar[dict[ET.Element, int] | None] = ContextVar(
    "correction_divisions", default=None
)


def set_duration(node: ET.Element, ns: str, value: Fraction) -> None:
    if node.find(q(ns, "grace")) is not None:
        return
    if value <= 0:
        raise ValueError("节奏修正后的音符时值必须为正数")
    duration = node.find(q(ns, "duration"))
    if duration is None:
        duration = ET.Element(q(ns, "duration"))
        index = next(
            (
                i + 1
                for i, child in enumerate(node)
                if local(child.tag) in {"pitch", "rest", "unpitched"}
            ),
            0,
        )
        node.insert(index, duration)
    duration.text = str(value)


_NOTE_VALUES = {
    "maxima": Fraction(32),
    "long": Fraction(16),
    "breve": Fraction(8),
    "whole": Fraction(4),
    "half": Fraction(2),
    "quarter": Fraction(1),
    "eighth": Fraction(1, 2),
    "16th": Fraction(1, 4),
    "32nd": Fraction(1, 8),
    "64th": Fraction(1, 16),
    "128th": Fraction(1, 32),
    "256th": Fraction(1, 64),
    "512th": Fraction(1, 128),
    "1024th": Fraction(1, 256),
}


def nominal_duration(note: ET.Element, ns: str) -> Fraction | None:
    base = _NOTE_VALUES.get(note.findtext(q(ns, "type")) or "")
    if base is None:
        return None
    return base * (2 - Fraction(1, 2 ** len(note.findall(q(ns, "dot")))))


def ratio_of(note: ET.Element, ns: str) -> Fraction:
    mod = note.find(q(ns, "time-modification"))
    if mod is None:
        return Fraction(1)
    try:
        ratio = Fraction(
            int(mod.findtext(q(ns, "normal-notes")) or ""),
            int(mod.findtext(q(ns, "actual-notes")) or ""),
        )
    except (ValueError, ZeroDivisionError) as exc:
        raise ValueError("无法确定连音的时值比例") from exc
    if ratio <= 0:
        raise ValueError("连音时值比例必须为正数")
    return ratio


def _shared_divisions(measure_lists: list[list[ET.Element]], ns: str) -> dict[int, int]:
    declarations: dict[int, int] = {}
    for measures in measure_lists:
        for index, measure in enumerate(measures):
            value = measure.findtext(f"{q(ns, 'attributes')}/{q(ns, 'divisions')}")
            if value:
                declarations.setdefault(index, int(value))
    return declarations


def _effective_divisions(
    root: ET.Element, ns: str, state: DocumentState | None
) -> dict[ET.Element, int]:
    """Mirror MusicXML page declarations and per-part inheritance."""
    state = state or DocumentState()
    parts = list(root.findall(q(ns, "part")))
    measure_lists = [list(part.findall(q(ns, "measure"))) for part in parts]
    declarations = _shared_divisions(measure_lists, ns)
    result = {}
    for part_index, (part, measures) in enumerate(
        zip(parts, measure_lists, strict=True), 1
    ):
        key = part.get("id") or str(part_index)
        prior = key in state.divisions_by_part
        divisions = state.divisions_by_part.get(key, state.divisions)
        for index, measure in enumerate(measures):
            if not prior:
                divisions = declarations.get(index, divisions)
            declared = measure.findtext(f"{q(ns, 'attributes')}/{q(ns, 'divisions')}")
            if declared:
                divisions = int(declared)
            if divisions <= 0:
                raise ValueError("MusicXML divisions 必须为正整数")
            result[measure] = divisions
    return result


def effective_divisions(root: ET.Element, ns: str, measure: ET.Element) -> int:
    active = _ACTIVE_DIVISIONS.get()
    if active is not None and measure in active:
        return active[measure]
    return _effective_divisions(root, ns, None).get(measure, 1)


def _snapshot(
    root: ET.Element, ns: str, state: DocumentState | None = None
) -> list[MeasureSnapshot]:
    result = []
    effective = _effective_divisions(root, ns, state)
    for part in root.findall(q(ns, "part")):
        measures = list(part.findall(q(ns, "measure")))
        for measure in measures:
            columns, positions = read_columns(measure, ns)
            result.append(
                MeasureSnapshot(
                    measure,
                    effective[measure],
                    columns,
                    positions,
                )
            )
    return result


def _same_columns(old: list[Column], new: list[Column]) -> bool:
    return len(old) == len(new) and all(
        a.notes == b.notes and a.duration == b.duration for a, b in zip(old, new)
    )


def _repair(snapshot: MeasureSnapshot, ns: str) -> int:
    measure = snapshot.measure
    new, _ = read_columns(measure, ns)
    old = snapshot.columns
    if _same_columns(old, new):
        if any("/" in (node.text or "") for node in measure.iter(q(ns, "duration"))):
            return _normalize_divisions(snapshot, ns)
        return snapshot.divisions
    if len(measure.findall(f"{q(ns, 'attributes')}/{q(ns, 'divisions')}")) > 1:
        raise ValueError("小节内多次变更 divisions，无法安全调整节奏")
    plan = align_columns(old, new)
    # 单声部本身没有显式游标时，保留记号和音符的原有顺序。
    if plan.multiple_lanes or any(
        local(node.tag) in {"backup", "forward"} for node in measure
    ):
        restore_cursor(snapshot, ns, plan)
    return _normalize_divisions(snapshot, ns)


def _ensure_divisions(measure: ET.Element, ns: str, value: int) -> None:
    attrs = measure.find(q(ns, "attributes"))
    if attrs is None:
        attrs = ET.Element(q(ns, "attributes"))
        position = next(
            (i for i, child in enumerate(measure) if local(child.tag) != "print"), 0
        )
        measure.insert(position, attrs)
    divisions = attrs.find(q(ns, "divisions"))
    if divisions is None:
        divisions = ET.Element(q(ns, "divisions"))
        attrs.insert(0, divisions)
    divisions.text = str(value)


def _scale_playback_offsets(measure: ET.Element, ns: str, factor: int) -> None:
    for note in measure.findall(q(ns, "note")):
        for attr in ("attack", "release"):
            if attr in note.attrib:
                note.set(attr, str(Decimal(note.attrib[attr]) * factor))


def _normalize_divisions(snapshot: MeasureSnapshot, ns: str) -> int:
    measure = snapshot.measure
    timed = [
        node
        for node in measure.iter()
        if local(node.tag) in {"duration", "offset"} and node.text
    ]
    fractions = [(node, Fraction(node.text)) for node in timed]
    factor = lcm(*(value.denominator for _, value in fractions))
    if factor == 1:
        return snapshot.divisions
    if len(measure.findall(f"{q(ns, 'attributes')}/{q(ns, 'divisions')}")) > 1:
        raise ValueError("小节内多次变更 divisions，无法安全调整节奏")
    for node, value in fractions:
        node.text = str(int(value * factor))

    _scale_playback_offsets(measure, ns, factor)
    _ensure_divisions(measure, ns, snapshot.divisions * factor)
    return snapshot.divisions * factor


@contextmanager
def rhythm_edit(
    root: ET.Element,
    ns: str,
    *,
    enabled: bool = True,
    document_state: DocumentState | None = None,
) -> Iterator[None]:
    if not enabled:
        yield
        return
    snapshots = _snapshot(root, ns, document_state)
    token = _ACTIVE_DIVISIONS.set({s.measure: s.divisions for s in snapshots})
    try:
        yield
        expected = {s.measure: _repair(s, ns) for s in snapshots}
        # A local divisions change can affect both later measures and another
        # part with a shared declaration. Restore the original effective
        # values only where inheritance would otherwise change them.
        while True:
            actual = _effective_divisions(root, ns, document_state)
            mismatches = [m for m, value in expected.items() if actual[m] != value]
            if not mismatches:
                break
            for measure in mismatches:
                _ensure_divisions(measure, ns, expected[measure])
    finally:
        _ACTIVE_DIVISIONS.reset(token)
