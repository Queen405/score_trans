"""Repair MusicXML cursor movement after local rhythm edits.

All positions are Fractions in the measure's original divisions. Only touched
measures are rewritten; independent voice/staff lanes keep their source onset.
"""

from __future__ import annotations

from collections import defaultdict
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from fractions import Fraction
from decimal import Decimal
from math import lcm
from collections.abc import Iterator
import xml.etree.ElementTree as ET

from ...models.score import DocumentState

Lane = tuple[str, str]
_ACTIVE_DIVISIONS: ContextVar[dict[ET.Element, int] | None] = ContextVar(
    "correction_divisions", default=None
)


def q(ns: str, name: str) -> str:
    return f"{{{ns}}}{name}" if ns else name


def local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def lane_of(note: ET.Element, ns: str) -> Lane:
    voice = (note.findtext(q(ns, "voice")) or "1").strip() or "1"
    staff = (note.findtext(q(ns, "staff")) or "1").strip() or "1"
    return voice, staff


def duration_of(node: ET.Element, ns: str) -> Fraction:
    return Fraction(node.findtext(q(ns, "duration")) or "0")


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


@dataclass(slots=True)
class Column:
    notes: list[ET.Element]
    lane: Lane
    start: Fraction
    duration: Fraction


@dataclass(slots=True)
class MeasureSnapshot:
    measure: ET.Element
    divisions: int
    columns: list[Column]
    positions: dict[ET.Element, Fraction]


def _read_columns(
    measure: ET.Element, ns: str
) -> tuple[list[Column], dict[ET.Element, Fraction]]:
    columns: list[Column] = []
    positions: dict[ET.Element, Fraction] = {}
    cursor = Fraction(0)
    for node in measure:
        tag = local(node.tag)
        positions[node] = cursor
        if tag == "backup":
            cursor = max(Fraction(0), cursor - duration_of(node, ns))
        elif tag == "forward":
            cursor += duration_of(node, ns)
        elif tag == "note":
            if node.find(q(ns, "grace")) is not None:
                continue
            if node.find(q(ns, "chord")) is not None and columns:
                columns[-1].notes.append(node)
                positions[node] = columns[-1].start
                continue
            duration = duration_of(node, ns)
            columns.append(Column([node], lane_of(node, ns), cursor, duration))
            cursor += duration
    return columns, positions


def _effective_divisions(
    root: ET.Element, ns: str, state: DocumentState | None
) -> dict[ET.Element, int]:
    """Mirror MusicXML page declarations and per-part inheritance."""
    state = state or DocumentState()
    parts = list(root.findall(q(ns, "part")))
    measure_lists = [list(part.findall(q(ns, "measure"))) for part in parts]
    declarations: dict[int, int] = {}
    for measures in measure_lists:
        for index, measure in enumerate(measures):
            value = measure.findtext(f"{q(ns, 'attributes')}/{q(ns, 'divisions')}")
            if value:
                declarations.setdefault(index, int(value))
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
            columns, positions = _read_columns(measure, ns)
            result.append(
                MeasureSnapshot(
                    measure,
                    effective[measure],
                    columns,
                    positions,
                )
            )
    return result


def _forward_lane(node: ET.Element, snapshot: MeasureSnapshot, ns: str) -> Lane:
    if node.find(q(ns, "voice")) is not None and node.find(q(ns, "staff")) is not None:
        return lane_of(node, ns)
    children = list(snapshot.positions)
    if node not in children:
        return lane_of(node, ns)
    i = children.index(node)
    for adjacent in (children[i + 1 :], reversed(children[:i])):
        for child in adjacent:
            tag = local(child.tag)
            if tag == "backup":
                break
            if tag == "note" and child.find(q(ns, "grace")) is None:
                voice, staff = lane_of(child, ns)
                return (
                    node.findtext(q(ns, "voice")) or voice,
                    node.findtext(q(ns, "staff")) or staff,
                )
    return lane_of(node, ns)


def _same_columns(old: list[Column], new: list[Column]) -> bool:
    return len(old) == len(new) and all(
        a.notes == b.notes and a.duration == b.duration for a, b in zip(old, new)
    )


def _repair(snapshot: MeasureSnapshot, ns: str) -> int:
    measure = snapshot.measure
    new, _ = _read_columns(measure, ns)
    old = snapshot.columns
    if _same_columns(old, new):
        if any("/" in (node.text or "") for node in measure.iter(q(ns, "duration"))):
            return _normalize_divisions(snapshot, ns)
        return snapshot.divisions
    if len(measure.findall(f"{q(ns, 'attributes')}/{q(ns, 'divisions')}")) > 1:
        raise ValueError("小节内多次变更 divisions，无法安全调整节奏")
    # A chord leader may have been removed; any surviving member identifies the
    # original column. One ordinary onset contributes duration only once.
    by_note = {note: i for i, col in enumerate(old) for note in col.notes}
    owners: dict[int, Column] = {}
    new_to_old: dict[ET.Element, int] = {}
    for col in new:
        indices = {by_note[n] for n in col.notes if n in by_note}
        if len(indices) > 1:
            raise ValueError("无法安全合并不同起拍的音符")
        if indices:
            index = indices.pop()
            if index in owners:
                raise ValueError("无法安全拆分原有和弦起拍")
            owners[index] = col
            new_to_old[col.notes[0]] = index
    old_by_lane: dict[Lane, list[int]] = defaultdict(list)
    for i, col in enumerate(old):
        old_by_lane[col.lane].append(i)
    new_by_lane: dict[Lane, list[Column]] = defaultdict(list)
    for col in new:
        new_by_lane[col.lane].append(col)
    # Inserted columns go before the next original column in their lane or
    # after its last original column. Original explicit gaps are retained.
    additions: dict[int, list[Column]] = defaultdict(list)
    tails: dict[Lane, list[Column]] = defaultdict(list)
    for lane, lane_cols in new_by_lane.items():
        pending = []
        for col in lane_cols:
            index = new_to_old.get(col.notes[0])
            if index is None:
                pending.append(col)
            else:
                additions[index].extend(pending)
                pending = []
        tails[lane].extend(pending)
    targets: dict[ET.Element, Fraction] = {}
    shifts: dict[Lane, list[tuple[Fraction, Fraction]]] = defaultdict(list)
    for lane in old_by_lane.keys() | new_by_lane.keys():
        delta = Fraction(0)
        end = Fraction(0)
        for i in old_by_lane[lane]:
            col = old[i]
            at = col.start + delta
            for inserted in additions[i]:
                targets[inserted.notes[0]] = at
                at += inserted.duration
                delta += inserted.duration
            current = owners.get(i)
            if current is not None:
                targets[current.notes[0]] = at
            delta += (current.duration if current is not None else 0) - col.duration
            end = col.start + col.duration + delta
            shifts[lane].append((col.start + col.duration, delta))
        for inserted in tails[lane]:
            targets[inserted.notes[0]] = end
            end += inserted.duration

    # Sequential single-lane scores do not need new cursor elements; preserving
    # their child order also preserves the positions of ordinary directions.
    has_cursor = any(local(n.tag) in {"backup", "forward"} for n in measure)
    if has_cursor or len(new_by_lane) > 1 or len(old_by_lane) > 1:
        children = list(measure)
        for child in children:
            measure.remove(child)
        cursor = Fraction(0)

        def move(target: Fraction) -> None:
            nonlocal cursor
            if target < 0:
                raise ValueError("节奏修正导致负起拍，无法安全应用")
            if cursor != target:
                tag = "forward" if target > cursor else "backup"
                node = ET.SubElement(measure, q(ns, tag))
                ET.SubElement(node, q(ns, "duration")).text = str(abs(target - cursor))
                cursor = target

        for child in children:
            tag = local(child.tag)
            if tag == "backup":
                continue
            if tag == "forward":
                # Preserve explicit gaps, including a trailing forward.

                at = snapshot.positions.get(child, cursor)
                lane = _forward_lane(child, snapshot, ns)
                delta = next(
                    (d for end, d in reversed(shifts[lane]) if end <= at), Fraction(0)
                )
                move(at + delta)
                measure.append(child)
                cursor += duration_of(child, ns)
                continue
            if tag == "note" and child in targets:
                move(targets[child])
                cursor += duration_of(child, ns)
            elif (
                tag == "note"
                and child.find(q(ns, "grace")) is not None
                and child in snapshot.positions
            ):
                at = snapshot.positions[child]
                delta = next(
                    (d for end, d in reversed(shifts[lane_of(child, ns)]) if end <= at),
                    Fraction(0),
                )
                move(at + delta)
            elif (
                tag in {"direction", "harmony", "figured-bass"}
                and child in snapshot.positions
            ):
                at = snapshot.positions[child]
                if (
                    child.find(q(ns, "voice")) is not None
                    or child.find(q(ns, "staff")) is not None
                ):
                    delta = next(
                        (
                            d
                            for end, d in reversed(shifts[lane_of(child, ns)])
                            if end <= at
                        ),
                        Fraction(0),
                    )
                    at += delta
                move(at)
            measure.append(child)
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

    for note in measure.findall(q(ns, "note")):
        for attr in ("attack", "release"):
            if attr in note.attrib:
                note.set(attr, str(Decimal(note.attrib[attr]) * factor))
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
