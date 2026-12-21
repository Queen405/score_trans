"""生成缺席分谱的占位小节。时值单位属于各自的 MusicXML 分谱。"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from copy import deepcopy
from dataclasses import dataclass, replace
from fractions import Fraction
from math import lcm

from ..parse.xml.structure import _page_declarations
from ..xml_utils import _q


@dataclass(frozen=True, slots=True)
class Bar:
    model: ET.Element
    meter: tuple[int, int]
    divisions: int


def measure_grid(segments: list[list[ET.Element]], ns: str) -> list[list[Bar]]:
    """继承前一段拍号，调拍变化按本段各分谱共同声明的位置生效。"""
    grid = []
    last_number = -1
    meter = (4, 4)
    for parts in segments:
        measures = max((p.findall(_q(ns, "measure")) for p in parts), key=len)
        gaps = _reserve_gaps(parts, measures, ns)
        declarations = _page_declarations(parts, ns)
        row = []
        divisions = 1
        for i, measure in enumerate(measures, 1):
            meter = declarations.meters.get(i, meter)
            divisions = declarations.divisions.get(i, divisions)
            row.append(Bar(measure, meter, divisions))
        last_number = _unique_numbers(row, parts, last_number, ns)
        for part in gaps:
            _fill_gaps(part, row, gaps[part], ns)
        grid.append(row)
    return grid


def _reserve_gaps(
    parts: list[ET.Element], reference: list[ET.Element], ns: str
) -> dict[ET.Element, set[ET.Element]]:
    """先对齐缺口再读取调拍声明，避免把后面的变拍也移到缺失小节。"""
    numbers = [bar.get("number") for bar in reference]
    slots = {number: i for i, number in enumerate(numbers)}
    gaps = {}
    for part in parts:
        bars = part.findall(_q(ns, "measure"))
        if len(bars) == len(reference):
            continue
        indices = [slots.get(bar.get("number"), -1) for bar in bars]
        # 印刷号重复、乱序或不在参照分谱时，保留输入顺序并提示校对。
        if (
            len(slots) != len(reference)
            or None in slots
            or -1 in indices
            or sorted(set(indices)) != indices
        ):
            continue
        gaps[part] = _insert_placeholders(
            part, dict(zip(indices, bars, strict=True)), len(reference), ns
        )
    return gaps


def _insert_placeholders(
    part: ET.Element, placed: dict[int, ET.Element], size: int, ns: str
) -> set[ET.Element]:
    """先放置空节点，让后续拍号与时值计算基于完整小节列。"""
    missing = {i: ET.Element(_q(ns, "measure")) for i in range(size) if i not in placed}
    placed.update(missing)
    part[:] = [placed[i] for i in range(size)]
    return set(missing.values())


def _fill_gaps(
    part: ET.Element, grid: list[Bar], missing: set[ET.Element], ns: str
) -> None:
    """休止沿用本分谱的时值单位。若需更细的单位，紧随其后的原音符恢复原单位。"""
    staves = int(part.findtext(f".//{_q(ns, 'staves')}") or "1")
    path = f"{_q(ns, 'attributes')}/{_q(ns, 'divisions')}"
    units = grid[0].divisions
    previous_gap = False
    for i, measure in enumerate(part):
        if measure in missing:
            part[i] = silent_bar(replace(grid[i], divisions=units), ns, staves)
            previous_gap = True
            continue
        if previous_gap:
            restore_divisions(measure, ns, str(units))
        units = int(measure.findtext(path) or units)
        previous_gap = False


def _unique_numbers(
    bars: list[Bar], parts: list[ET.Element], last: int, ns: str
) -> int:
    """后段从 1 重新编号时延续前段。已连续编号或留有跳号的原谱保持原号。"""
    numbers = []
    for bar in bars:
        raw = bar.model.get("number", "")
        if raw.isdecimal():
            last = max(last + 1, int(raw))
            raw = str(last)
        numbers.append(raw)
    for part in parts:
        for m, number in zip(part.findall(_q(ns, "measure")), numbers):
            if number:
                m.set("number", number)
    return last


def _append_rest(
    m: ET.Element, ns: str, staff: int, staves: int, duration: str
) -> None:
    if staff > 1:
        backup = ET.SubElement(m, _q(ns, "backup"))
        ET.SubElement(backup, _q(ns, "duration")).text = duration
    note = ET.SubElement(m, _q(ns, "note"))
    ET.SubElement(note, _q(ns, "rest"), {"measure": "yes"})
    ET.SubElement(note, _q(ns, "duration")).text = duration
    if staves > 1:
        ET.SubElement(note, _q(ns, "voice")).text = str(staff)
        ET.SubElement(note, _q(ns, "staff")).text = str(staff)


def silent_bar(bar: Bar, ns: str, staves: int) -> ET.Element:
    """只复制时序结构，绝不复制其他乐器的音符、文字与定位 ID。"""
    beats, beat_type = bar.meter
    length = Fraction(4 * beats, beat_type)
    divisions = lcm(bar.divisions, length.denominator)
    measure = ET.Element(_q(ns, "measure"), {"number": bar.model.get("number", "")})
    attrs = ET.SubElement(measure, _q(ns, "attributes"))
    ET.SubElement(attrs, _q(ns, "divisions")).text = str(divisions)
    time = ET.SubElement(attrs, _q(ns, "time"))
    ET.SubElement(time, _q(ns, "beats")).text = str(beats)
    ET.SubElement(time, _q(ns, "beat-type")).text = str(beat_type)
    if staves > 1:
        ET.SubElement(attrs, _q(ns, "staves")).text = str(staves)
    for staff in range(1, staves + 1):
        _append_rest(measure, ns, staff, staves, str(int(length * divisions)))
    for original in bar.model.findall(_q(ns, "barline")):
        line = deepcopy(original)
        for item in line.iter():
            item.attrib.pop("id", None)
        measure.insert(0 if line.get("location") == "left" else len(measure), line)
    return measure


def restore_divisions(measure: ET.Element, ns: str, divisions: str) -> None:
    """替换掉含 divisions 的占位小节后，后续音符仍按原文件的单位计时。"""
    attrs = measure.find(_q(ns, "attributes"))
    if attrs is None:
        attrs = ET.Element(_q(ns, "attributes"))
        measure.insert(int(measure.find(_q(ns, "print")) is not None), attrs)
    if attrs.find(_q(ns, "divisions")) is None:
        element = ET.Element(_q(ns, "divisions"))
        element.text = divisions
        attrs.insert(0, element)
