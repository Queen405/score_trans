"""以 Audiveris 的谱表和小节线验证同一张图上被误分为两个乐章的合奏。"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass

from .omr_staff_pair import StaffPair


@dataclass(frozen=True, slots=True)
class SystemGrid:
    bars: tuple[tuple[int, int], ...]
    staves: int

    @classmethod
    def read(cls, system: ET.Element) -> SystemGrid:
        bars = tuple(
            (int(stack.attrib["left"]), int(stack.attrib["right"]))
            for stack in system.findall("stack")
        )
        return cls(bars, len(system.findall("part/staff")))

    def agrees_with(self, other: SystemGrid) -> bool:
        # 整行左右边缘相同很常见，至少再核对两条内部小节线。
        if len(self.bars) < 3 or len(self.bars) != len(other.bars):
            return False
        for (left, right), (x1, x2) in zip(self.bars, other.bars, strict=True):
            if right <= left or x2 <= x1:
                return False
            tolerance = min(4, max(1, (right - left) // 50))
            if abs(left - x1) > tolerance or abs(right - x2) > tolerance:
                return False
        return True


@dataclass(frozen=True, slots=True)
class ParallelSystem:
    count: int
    pair: StaffPair | None


def _braced_pair(system: ET.Element, ids: list[str]) -> bool:
    parts = system.findall("part")[-2:]
    if [p.get("id") for p in parts] != ids:
        return False
    staves = [s.get("id") for p in parts for s in p.findall("staff")]
    return any(
        g.get("symbol") == "brace"
        and [g.get("first-staff"), g.get("last-staff")] == staves
        for g in system.findall("part-group")
    )


def _staff_pair(systems: list[ET.Element]) -> StaffPair | None:
    # 下一行末尾是双谱表乐器，后续行的大括号也明确连接了这两个独立分谱。
    singles = systems[0].findall("part")
    if len(singles) != 2 or any(len(p.findall("staff")) != 1 for p in singles):
        return None
    ids = [p.attrib["id"] for p in singles]
    combined = systems[1].findall("part")[-1]
    if len(combined.findall("staff")) != 2 or combined.get("id") in ids:
        return None
    if not any(_braced_pair(s, ids) for s in systems[2:]):
        return None
    return StaffPair("P" + combined.attrib["id"], "P" + ids[0], "P" + ids[1])


def _parallel_system(upper: ET.Element, lower: ET.Element) -> ParallelSystem | None:
    first, following = upper.findall("system"), lower.findall("system")
    if len(first) != 1 or len(following) < 2 or following[0].get("indented") != "true":
        return None
    top, bottom = SystemGrid.read(first[0]), SystemGrid.read(following[0])
    if not top.staves or not bottom.staves or not top.agrees_with(bottom):
        return None
    # 下一完整行应包含两截谱表。两行独奏就算各有三小节也不能拼成合奏。
    if top.staves + bottom.staves != len(following[1].findall("part/staff")):
        return None
    return ParallelSystem(len(top.bars), _staff_pair(following))


def parallel_prefixes(
    sheet: ET.Element, movement_count: int
) -> dict[int, ParallelSystem]:
    """只有逻辑页与导出片段逐一对应，才允许使用几何证据。"""
    pages = sheet.findall("page")
    if len(pages) != movement_count:
        return {}
    return {
        i: matched
        for i, (upper, lower) in enumerate(zip(pages, pages[1:]), 1)
        if (matched := _parallel_system(upper, lower))
    }
