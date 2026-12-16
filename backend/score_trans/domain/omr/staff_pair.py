"""同一大谱表可能交替导出为一个双谱表分谱和两个独立分谱。

保留原 XML 分谱供符号校正，只在读谱时用可见谱表还原左右手。每次读入都
重新检查隐藏小节，人工校正写入的新音符不能被之前的分组结论覆盖。
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass

from ...models.score import JianpuScore
from ..xml_utils import _local_name, _q

_FIELD = "score-trans-staff-pair"


def _unmarked_rest(note: ET.Element, ns: str) -> bool:
    # 人工写入的延长记号、歌词和非整小节休止即使没有来源 ID，也不能覆盖。
    if note.find(f"{_q(ns, 'rest')}[@measure='yes']") is None:
        return False
    return all(
        _local_name(c.tag) in {"rest", "duration", "voice", "staff", "type", "dot"}
        for c in note
    )


def _empty_bar(bar: ET.Element, ns: str) -> bool:
    allowed = {"print", "attributes", "note", "backup", "forward"}
    if any(_local_name(item.tag) not in allowed for item in bar):
        return False
    if any("id" in item.attrib for item in bar.iter()):
        return False
    return all(_unmarked_rest(n, ns) for n in bar.findall(_q(ns, "note")))


def visible_bars(measures: list[ET.Element], ns: str) -> list[bool] | None:
    visible = True
    flags = []
    for measure in measures:
        details = measure.findall(f"{_q(ns, 'attributes')}/{_q(ns, 'staff-details')}")
        declarations = {
            item.get("print-object") for item in details if item.get("print-object")
        }
        if declarations:
            visible = declarations != {"no"}
        if not visible and not _empty_bar(measure, ns):
            return None
        flags.append(visible)
    return flags


@dataclass(frozen=True, slots=True)
class StaffPair:
    combined: str
    top: str
    bottom: str

    def record(self, root: ET.Element, ns: str) -> None:
        identification = root.find(_q(ns, "identification"))
        if identification is None:
            identification = ET.Element(_q(ns, "identification"))
            before = {"work", "movement-number", "movement-title"}
            position = sum(_local_name(e.tag) in before for e in root)
            root.insert(position, identification)
        misc = identification.find(_q(ns, "miscellaneous"))
        if misc is None:
            misc = ET.SubElement(identification, _q(ns, "miscellaneous"))
        field = ET.SubElement(misc, _q(ns, "miscellaneous-field"), {"name": _FIELD})
        field.text = " ".join([self.combined, self.top, self.bottom])

    def split_bars(self, root: ET.Element, ns: str) -> list[bool] | None:
        parts = {p.get("id"): p for p in root.findall(_q(ns, "part"))}
        ids = (self.combined, self.top, self.bottom)
        if len(set(ids)) != 3 or not all(i in parts for i in ids):
            return None
        both, upper, lower = (
            visible_bars(parts[i].findall(_q(ns, "measure")), ns) for i in ids
        )
        if not both or not upper or upper != lower:
            return None
        return upper if _complementary(both, upper) else None


def _complementary(combined: list[bool], split: list[bool]) -> bool:
    return any(combined) and any(split) and [not flag for flag in combined] == split


def _assign_hand(target: JianpuScore, single: JianpuScore, split: list[bool]) -> None:
    for i, separate in enumerate(split):
        if separate:
            measure = single.measures[i]
            for event in measure.events:
                event.staff = target.part_staff
            target.measures[i] = measure


def restore_staff_pair(root: ET.Element, ns: str, scores: list[JianpuScore]) -> None:
    """只有两套谱表逐小节互补，才能用独立谱表替换对应位置的空占位。"""
    path = f".//{_q(ns, 'miscellaneous-field')}[@name='{_FIELD}']"
    ids = (root.findtext(path) or "").split()
    if len(ids) != 3:
        return
    pair = StaffPair(*ids)
    flags = pair.split_bars(root, ns)
    if not flags:
        return
    grouped = [[s for s in scores if s.musicxml_part_id == pid] for pid in ids]
    if list(map(len, grouped)) != [2, 1, 1]:
        return
    hands, upper, lower = grouped
    if any(len(s.measures) != len(flags) for s in [*hands, *upper, *lower]):
        return
    _assign_hand(hands[0], upper[0], flags)
    _assign_hand(hands[1], lower[0], flags)
    scores[:] = [s for s in scores if s.musicxml_part_id not in (pair.top, pair.bottom)]
