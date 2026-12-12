"""按来源定位 XML 节点与所属小节，拒绝歧义位置。"""

from __future__ import annotations

import logging
import xml.etree.ElementTree as ET

from ...utils.warnings import localized_warning
from .entity_service import CorrectableEntity

logger = logging.getLogger(__name__)


def _detect_namespace(root: ET.Element) -> str:
    if root.tag.startswith("{"):
        return root.tag.split("}", 1)[0].lstrip("{")
    return ""


def _q(ns: str, name: str) -> str:
    return f"{{{ns}}}{name}" if ns else name


def _serialize(root: ET.Element, ns: str) -> str:
    if ns:
        ET.register_namespace("", ns)
    xml_bytes = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    return xml_bytes.decode("utf-8")


def _locator_matches(element_id: str, locator: str) -> bool:
    """Match one complete provenance segment, never a numeric id prefix.

    Audiveris note ids join sources with ``__`` (for example
    ``st__n-s1-i1__a-s1-i2``). Slurs use ``ss``/``se`` in MusicXML while the
    link map uses the common ``s`` role, and wedges share one locator between
    their ``-start`` and ``-stop`` directions.
    """
    if not element_id or not locator:
        return False
    segments = element_id.split("__")
    if locator in segments:
        return True
    if locator.startswith("wg-") and any(
        segment in {f"{locator}-start", f"{locator}-stop"} for segment in segments
    ):
        return True
    if locator.startswith(("s-", "t-")):
        suffix = locator[2:]
        prefixes = ("s", "t") if locator.startswith("s-") else ("t",)
        return any(
            f"{prefix}{side}-{suffix}" in segments
            for prefix in prefixes
            for side in ("s", "e")
        )
    return False


def _matching_elements(root: ET.Element, entity: CorrectableEntity) -> list[ET.Element]:
    return [
        element
        for element in root.iter()
        if _locator_matches(
            element.get(entity.musicxml_attribute, ""), entity.musicxml_locator
        )
    ]


def _single_matching_element(
    root: ET.Element, entity: CorrectableEntity
) -> ET.Element | None:
    matches = _matching_elements(root, entity)
    if not matches:
        # Audiveris 的 score-link-map 偶尔为结构元素引用了 MusicXML 未导出的 id
        # （谱号/调号通常只给首个标注 id）。这种幻影引用没有可删除的元素，
        # 跳过而非中断整批修正；真正的歧义（>1）仍需报错以免删错。
        localized_warning(
            logger,
            "warning.missingMark",
            "跳过无法定位的标记 %s：MusicXML 中无对应元素",
            id=entity.source_id,
        )
        return None
    if len(matches) > 1:
        raise ValueError(
            f"标记 {entity.source_id} 的 MusicXML 定位结果不唯一：{len(matches)}"
        )
    return matches[0]


def _ancestor(
    root: ET.Element,
    element: ET.Element,
    tag: str,
) -> ET.Element | None:
    for candidate in root.iter(tag):
        if candidate is element or element in candidate.iter():
            return candidate
    return None


def _parent(root: ET.Element, child: ET.Element) -> ET.Element | None:
    for candidate in root.iter():
        if child in candidate:
            return candidate
    return None


def _target_note(
    root: ET.Element, ns: str, entity: CorrectableEntity
) -> ET.Element | None:
    matched = _single_matching_element(root, entity)
    if matched is None:
        return None
    note = _ancestor(root, matched, _q(ns, "note"))
    if note is None:
        raise ValueError(f"标记 {entity.source_id} 未定位到音符")
    return note


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]
