"""按谱表、声线和横坐标查找可修改的音符列。"""

from __future__ import annotations

import statistics
import xml.etree.ElementTree as ET
from dataclasses import dataclass

from .entity_service import CorrectableEntity
from .xml_locator import _ancestor, _matching_elements, _q


def _matching_notes(
    root: ET.Element,
    ns: str,
    entity: CorrectableEntity,
) -> list[ET.Element]:
    notes: list[ET.Element] = []
    for target in _matching_elements(root, entity):
        note = _ancestor(root, target, _q(ns, "note"))
        if note is not None and note not in notes:
            notes.append(note)
    return notes


def _chord_notes(root: ET.Element, ns: str, note: ET.Element) -> list[ET.Element]:
    """Return the MusicXML notes that encode the same chord onset as ``note``."""
    measure = _ancestor(root, note, _q(ns, "measure"))
    if measure is None:
        return [note]
    notes = list(measure.findall(_q(ns, "note")))
    try:
        index = notes.index(note)
    except ValueError:
        return [note]
    first = index
    while first > 0 and notes[first].find(_q(ns, "chord")) is not None:
        first -= 1
    last = first + 1
    while last < len(notes) and notes[last].find(_q(ns, "chord")) is not None:
        last += 1
    return notes[first:last]


@dataclass(frozen=True, slots=True)
class _Column:
    """MusicXML 里同一 onset 的一组 note（和弦列）。"""

    center: float
    head: ET.Element
    tail: ET.Element
    voice: str
    staff: str


@dataclass(frozen=True, slots=True)
class _AnchorContext:
    """插入未识别符号时用到的上下文：候选列、最近锚点与几何容差。"""

    anchors: list[tuple[CorrectableEntity, ET.Element, ET.Element]]
    columns: list[_Column]
    nearest_entity: CorrectableEntity
    nearest_note: ET.Element
    measure: ET.Element
    glyph_x: float
    glyph_y: float
    tolerance: float
    voice: str
    staff: str
    explicit_measure: bool = False


# 二度叠置的和弦音会有约 0.6~1 个符头宽的横向错位，1.25 倍作为上限。
_CHORD_HEAD_WIDTH_RATIO = 1.25


def _xml_voice(ns: str, note: ET.Element) -> str:
    return (note.findtext(_q(ns, "voice")) or "1").strip() or "1"


def _xml_staff(ns: str, note: ET.Element) -> str:
    return (note.findtext(_q(ns, "staff")) or "1").strip() or "1"


def _column_tolerance(
    anchors: list[tuple[CorrectableEntity, ET.Element, ET.Element]],
    columns: list[_Column],
) -> float:
    """同列判定容差：取「半列距」与「1.25 倍符头宽」的较小值。

    后端拿不到 interline，因此用版面自身的量做尺度：符头宽度来自 OMR bounds，
    列距来自同一小节内相邻和弦列的中心距。两者都随扫描分辨率自适应。
    """
    widths = [item[0].bounds[2] for item in anchors if item[0].bounds[2] > 0]
    head_width = statistics.median(widths) if widths else 12.0
    centers = sorted({column.center for column in columns})
    gaps = sorted(
        right - left for left, right in zip(centers, centers[1:]) if right - left > 1.0
    )
    # 用第 10 百分位列距而不是最小列距：个别被拆开的和弦音会把最小列距压到几像素，
    # 从而把容差压没；p10 仍能挡住真正的相邻列（约半列距）。
    column_gap = gaps[max(0, len(gaps) // 10)] if gaps else 2.5 * head_width
    return max(3.0, min(0.5 * column_gap, _CHORD_HEAD_WIDTH_RATIO * head_width))
