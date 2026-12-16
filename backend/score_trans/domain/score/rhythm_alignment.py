"""按声部和谱表对齐修改前后的 MusicXML 同时起音列。"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from fractions import Fraction
import xml.etree.ElementTree as ET

Lane = tuple[str, str]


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


@dataclass(slots=True)
class RhythmPlan:
    targets: dict[ET.Element, Fraction] = field(default_factory=dict)
    shifts: dict[Lane, list[tuple[Fraction, Fraction]]] = field(default_factory=dict)
    multiple_lanes: bool = False

    def shifted(self, lane: Lane, at: Fraction) -> Fraction:
        # 只有原结束点已越过的列会影响该标记，未改动的谱表仍在原位置。
        for end, delta in reversed(self.shifts.get(lane, [])):
            if end <= at:
                return at + delta
        return at


def _match_columns(
    old: list[Column],
    new: list[Column],
) -> tuple[dict[int, Column], dict[ET.Element, int]]:
    # 删除和弦首音后，任一存活成员都能唯一确定原起音列。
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
    return owners, new_to_old


def _insertions(
    columns: list[Column],
    indices: dict[ET.Element, int],
) -> tuple[dict[int, list[Column]], list[Column]]:
    """新增列放到同声部的下一个原起音之前。找不到后继时追加在原末尾。"""
    additions: dict[int, list[Column]] = {}
    pending: list[Column] = []
    for column in columns:
        index = indices.get(column.notes[0])
        if index is None:
            pending.append(column)
        elif pending:
            additions[index] = pending
            pending = []
    return additions, pending


def align_columns(old: list[Column], new: list[Column]) -> RhythmPlan:
    owners, indices = _match_columns(old, new)
    old_by_lane: dict[Lane, list[int]] = defaultdict(list)
    for i, column in enumerate(old):
        old_by_lane[column.lane].append(i)
    new_by_lane: dict[Lane, list[Column]] = defaultdict(list)
    for column in new:
        new_by_lane[column.lane].append(column)
    plan = RhythmPlan(multiple_lanes=len(old_by_lane) > 1 or len(new_by_lane) > 1)
    for lane in old_by_lane.keys() | new_by_lane.keys():
        additions, tail = _insertions(new_by_lane[lane], indices)
        plan.shifts[lane] = []
        delta = end = Fraction(0)
        for index in old_by_lane[lane]:
            column = old[index]
            at = column.start + delta
            for inserted in additions.get(index, ()):
                plan.targets[inserted.notes[0]] = at
                at += inserted.duration
                delta += inserted.duration
            current = owners.get(index)
            if current is not None:
                plan.targets[current.notes[0]] = at
                delta += current.duration
            delta -= column.duration
            end = column.start + column.duration + delta
            plan.shifts[lane].append((column.start + column.duration, delta))
        for inserted in tail:
            plan.targets[inserted.notes[0]] = end
            end += inserted.duration
    return plan
