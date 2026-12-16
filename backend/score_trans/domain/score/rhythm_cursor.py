"""处理 MusicXML 声部游标，保留显式间隙与不随单个声部移动的记号。"""

from __future__ import annotations

from fractions import Fraction
import xml.etree.ElementTree as ET

from .rhythm_alignment import Column, Lane, MeasureSnapshot, RhythmPlan
from ..xml_utils import _local_name as local, _q as q


def lane_of(note: ET.Element, ns: str) -> Lane:
    voice = (note.findtext(q(ns, "voice")) or "1").strip() or "1"
    staff = (note.findtext(q(ns, "staff")) or "1").strip() or "1"
    return voice, staff


def duration_of(node: ET.Element, ns: str) -> Fraction:
    return Fraction(node.findtext(q(ns, "duration")) or "0")


def read_columns(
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


def _forward_lane(node: ET.Element, snapshot: MeasureSnapshot, ns: str) -> Lane:
    if node.find(q(ns, "voice")) is not None and node.find(q(ns, "staff")) is not None:
        return lane_of(node, ns)
    neighbor = _nearest_note(node, list(snapshot.positions), ns)
    if neighbor is None:
        return lane_of(node, ns)
    voice, staff = lane_of(neighbor, ns)
    return node.findtext(q(ns, "voice")) or voice, node.findtext(
        q(ns, "staff")
    ) or staff


def _nearest_note(
    node: ET.Element, children: list[ET.Element], ns: str
) -> ET.Element | None:
    if node not in children:
        return None
    i = children.index(node)
    for adjacent in (children[i + 1 :], reversed(children[:i])):
        # 不越过回退游标寻找下一声部的音符。
        for child in adjacent:
            tag = local(child.tag)
            if tag == "backup":
                break
            if tag == "note" and child.find(q(ns, "grace")) is None:
                return child
    return None


def _move(measure: ET.Element, ns: str, cursor: Fraction, target: Fraction) -> Fraction:
    if target < 0:
        raise ValueError("节奏修正导致负起拍，无法安全应用")
    if cursor != target:
        tag = "forward" if target > cursor else "backup"
        node = ET.SubElement(measure, q(ns, tag))
        ET.SubElement(node, q(ns, "duration")).text = str(abs(target - cursor))
    return target


def _mark_time(
    node: ET.Element, ns: str, snapshot: MeasureSnapshot, plan: RhythmPlan
) -> Fraction | None:
    at = snapshot.positions.get(node)
    if at is None:
        return None
    tag = local(node.tag)
    if tag == "note" and node.find(q(ns, "grace")) is not None:
        return plan.shifted(lane_of(node, ns), at)
    if tag in {"direction", "harmony", "figured-bass"}:
        if (
            node.find(q(ns, "voice")) is not None
            or node.find(q(ns, "staff")) is not None
        ):
            return plan.shifted(lane_of(node, ns), at)
        return at
    return None


def restore_cursor(snapshot: MeasureSnapshot, ns: str, plan: RhythmPlan) -> None:
    measure = snapshot.measure
    children = list(measure)
    del measure[:]
    cursor = Fraction(0)
    for child in children:
        tag = local(child.tag)
        if tag == "backup":
            continue
        if tag == "forward":
            at = snapshot.positions.get(child, cursor)
            shifted = plan.shifted(_forward_lane(child, snapshot, ns), at)
            cursor = _move(measure, ns, cursor, shifted) + duration_of(child, ns)
        elif child in plan.targets:
            cursor = _move(measure, ns, cursor, plan.targets[child]) + duration_of(
                child, ns
            )
        else:
            target = _mark_time(child, ns, snapshot, plan)
            if target is not None:
                cursor = _move(measure, ns, cursor, target)
        measure.append(child)
