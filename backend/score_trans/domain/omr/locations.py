"""将片段内的小节定位转换为合并后的分谱和小节编号。"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass

from ..xml_utils import _namespace, _q

Original = tuple[int, str, int, str]
Location = tuple[str, str]


def source_locations(roots: list[ET.Element]) -> dict[ET.Element, Original]:
    """用元素本身跟踪保留下来的小节。被替换的空占位不应再成为校正目标。"""
    result = {}
    for segment, root in enumerate(roots, 1):
        ns = _namespace(root.tag)
        for part in root.findall(_q(ns, "part")):
            for ordinal, bar in enumerate(part.findall(_q(ns, "measure")), 1):
                result[bar] = (
                    segment,
                    part.get("id", ""),
                    ordinal,
                    bar.get("number", ""),
                )
    return result


def _mark_locations(
    bar: ET.Element, location: Location, marks: dict[str, Location | None]
) -> None:
    # 原谱中连线可能跨小节。只有唯一命中的来源才能修正坐标推断的归属。
    for element in bar.iter():
        for key in element.get("id", "").split("__"):
            if not key or key == "st":
                continue
            marks[key] = location if marks.get(key, location) == location else None


@dataclass(slots=True)
class MovementLocations:
    bars: dict[Original, Location]
    marks: dict[str, Location | None]

    @classmethod
    def resolve(
        cls, root: ET.Element, original: dict[ET.Element, Original]
    ) -> MovementLocations:
        ns = _namespace(root.tag)
        result = cls({}, {})
        for part in root.findall(_q(ns, "part")):
            for bar in part.findall(_q(ns, "measure")):
                if bar not in original:
                    continue
                key = original[bar]
                target = part.attrib["id"], bar.get("number", "")
                result.bars[key] = target
                _mark_locations(bar, target, result.marks)
        return result

    def relink(self, item: dict) -> None:
        """已识别元素优先使用 XML 来源，未识别的候选使用引擎记录的逻辑页。"""
        hint = item.get("measure") or {}
        mark = item.get("musicxml_locator") or {}
        location = self.marks.get(mark.get("contains", ""))
        if location is None and "segment" in hint:
            location = self.bars.get(
                (hint["segment"], hint["part_id"], hint.get("ordinal"), hint["number"])
            )
            if location is None:
                item.pop("measure", None)
                return
        if location is not None:
            item["measure"] = {"part_id": location[0], "number": location[1]}
