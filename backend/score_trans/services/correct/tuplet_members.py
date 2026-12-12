"""通过来源、声部和和弦确定连音成员，定位过程中不改写 MusicXML。"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass

from .entity_service import CorrectableEntity
from .note_columns import _chord_notes, _matching_notes, _xml_staff, _xml_voice
from .xml_locator import _ancestor, _q

Boundary = tuple[ET.Element, ET.Element]


@dataclass(slots=True)
class TupletGroup:
    members: set[ET.Element]
    boundaries: list[Boundary]


def _tuplet_ids(note: ET.Element) -> set[str]:
    return {
        part
        for part in (note.get("id") or "").split("__")
        if re.fullmatch(r"tu-s\d+-i\d+", part)
    }


def _tuplet_marks(note: ET.Element, ns: str) -> list[ET.Element]:
    return note.findall(f"{_q(ns, 'notations')}/{_q(ns, 'tuplet')}")


def _boundaries(
    root: ET.Element,
    ns: str,
    entity: CorrectableEntity,
    matched: list[ET.Element],
    matched_columns: set[ET.Element],
) -> tuple[ET.Element, ET.Element, list[Boundary]]:
    boundaries = [
        (note, mark)
        for note in root.iter(_q(ns, "note"))
        if note in matched_columns
        for mark in _tuplet_marks(note, ns)
    ]
    starts = [(n, m) for n, m in boundaries if m.get("type") == "start"]
    stops = [(n, m) for n, m in boundaries if m.get("type") == "stop"]
    pairs = [
        (a, b)
        for a in starts
        for b in stops
        if (a[1].get("number") or "1") == (b[1].get("number") or "1")
    ]
    if len(pairs) > 1:
        expected = {"TUPLET_THREE": "3", "TUPLET_SIX": "6"}.get(entity.shape.upper())
        pairs = [
            (a, b)
            for a, b in pairs
            if expected
            and a[1].findtext(f"{_q(ns, 'tuplet-actual')}/{_q(ns, 'tuplet-number')}")
            == expected
        ]
    if len(pairs) == 1:
        (first, _), (last, _) = pairs[0]
        selected_boundaries = [pairs[0][0], pairs[0][1]]
    elif (
        not pairs
        and len(boundaries) == 1
        and entity.musicxml_locator.startswith("tu-s")
        and all(_tuplet_ids(n) == {entity.musicxml_locator} for n in matched)
    ):
        # 只有一个边界时依靠来源确定成员，相邻的无标记连音可能属于本组。
        first, last = matched[0], matched[-1]
        selected_boundaries = boundaries
        for n in (first, last):
            measure = _ancestor(root, n, _q(ns, "measure"))
            if measure is None:
                raise ValueError(f"连音组缺少小节：{entity.source_id}")
            lane_notes = [
                item
                for item in measure.findall(_q(ns, "note"))
                if (_xml_voice(ns, item), _xml_staff(ns, item))
                == (_xml_voice(ns, n), _xml_staff(ns, n))
            ]
            i = lane_notes.index(n)
            for adjacent in lane_notes[max(0, i - 1) : i + 2]:
                if (
                    adjacent not in matched
                    and not _tuplet_ids(adjacent)
                    and adjacent.find(_q(ns, "time-modification")) is not None
                ):
                    raise ValueError(f"连音组成员可能不完整：{entity.source_id}")
    else:
        raise ValueError(f"无法安全确定连音组边界：{entity.source_id}")

    return first, last, selected_boundaries


def locate_tuplet(root: ET.Element, ns: str, entity: CorrectableEntity) -> TupletGroup:
    matched = _matching_notes(root, ns, entity)
    if not matched:
        raise ValueError(f"无法定位连音标记：{entity.source_id}")
    matched_columns = {
        n
        for member in matched
        for n in _chord_notes(root, ns, member)
        if n.find(_q(ns, "grace")) is None
    }

    first, last, selected_boundaries = _boundaries(
        root, ns, entity, matched, matched_columns
    )
    members = set(matched_columns)
    first_measure = _ancestor(root, first, _q(ns, "measure"))
    last_measure = _ancestor(root, last, _q(ns, "measure"))
    if first_measure is None or last_measure is None:
        raise ValueError(f"连音组缺少小节：{entity.source_id}")
    # 只有同一声部内的两个端点可以补全中间成员。跨声部成员必须有明确来源。
    if first_measure is last_measure and (
        _xml_voice(ns, first),
        _xml_staff(ns, first),
    ) == (_xml_voice(ns, last), _xml_staff(ns, last)):
        notes = list(first_measure.findall(_q(ns, "note")))
        lo, hi = sorted((notes.index(first), notes.index(last)))
        for n in notes[lo : hi + 1]:
            if (_xml_voice(ns, n), _xml_staff(ns, n)) != (
                _xml_voice(ns, first),
                _xml_staff(ns, first),
            ):
                continue
            if n.find(_q(ns, "grace")) is not None:
                continue
            if n.find(_q(ns, "chord")) is not None and any(
                member in members for member in _chord_notes(root, ns, n)
            ):
                members.add(n)
                continue
            if n not in members and _tuplet_ids(n) - {entity.musicxml_locator}:
                raise ValueError(f"连音组成员归属冲突：{entity.source_id}")
            if n not in members and n.find(_q(ns, "time-modification")) is None:
                raise ValueError(f"连音组中间音符缺少时值比例：{entity.source_id}")
            members.add(n)
    elif first_measure is not last_measure and len(matched) <= 2:
        raise ValueError(f"跨小节连音成员无法完整确认：{entity.source_id}")
    members.update(
        n
        for member in list(members)
        for n in _chord_notes(root, ns, member)
        if n.find(_q(ns, "grace")) is None
    )

    return TupletGroup(members, selected_boundaries)
