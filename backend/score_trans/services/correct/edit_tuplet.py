"""校验完整的连音成员后，以精确比例调整时值。"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from copy import deepcopy
from fractions import Fraction

from ...domain.constants import MUSICXML_NO_IMPLICIT_TUPLET_ID
from .entity_service import CorrectableEntity
from .note_columns import _chord_notes, _matching_notes, _xml_staff, _xml_voice
from .note_values import (
    _insert_note_child,
    _measure_divisions,
    _sync_rhythm_from_leader,
)
from .rhythm_timeline import (
    nominal_duration,
    ratio_of,
    set_duration,
)
from .xml_locator import _ancestor, _q


def _tuplet_ids(note: ET.Element) -> set[str]:
    return {
        part
        for part in (note.get("id") or "").split("__")
        if re.fullmatch(r"tu-s\d+-i\d+", part)
    }


def _tuplet_marks(note: ET.Element, ns: str) -> list[ET.Element]:
    return note.findall(f"{_q(ns, 'notations')}/{_q(ns, 'tuplet')}")


def _edit_tuplet(
    root: ET.Element,
    ns: str,
    entity: CorrectableEntity,
    replacement: tuple[int, int] | None,
) -> bool:
    """Edit one identified tuplet, including its sounding duration."""
    matched = _matching_notes(root, ns, entity)
    if not matched:
        raise ValueError(f"无法定位连音标记：{entity.source_id}")
    matched_columns = {
        n
        for member in matched
        for n in _chord_notes(root, ns, member)
        if n.find(_q(ns, "grace")) is None
    }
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
        (first, start_mark), (last, stop_mark) = pairs[0]
        selected_boundaries = [pairs[0][0], pairs[0][1]]
    elif (
        not pairs
        and len(boundaries) == 1
        and entity.musicxml_locator.startswith("tu-s")
        and all(_tuplet_ids(n) == {entity.musicxml_locator} for n in matched)
    ):
        # Audiveris sometimes leaves a lone start on a wrongly recognized
        # tuplet. Its exact provenance still identifies all attached notes.
        # Do not guess if an adjacent unlabeled ratio might be a missing member.
        first, last = matched[0], matched[-1]
        start_mark = boundaries[0][1]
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
    members = set(matched_columns)
    first_measure = _ancestor(root, first, _q(ns, "measure"))
    last_measure = _ancestor(root, last, _q(ns, "measure"))
    if first_measure is None or last_measure is None:
        raise ValueError(f"连音组缺少小节：{entity.source_id}")
    # Exact provenance supplies cross-voice members. Fill intervening notes
    # only for a same-lane start/end pair.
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
    shape_counts = {"TUPLET_THREE": (3, 2), "TUPLET_SIX": (6, 4)}.get(
        entity.shape.upper()
    )
    try:
        actual = int(
            start_mark.findtext(f"{_q(ns, 'tuplet-actual')}/{_q(ns, 'tuplet-number')}")
            or "0"
        )
        normal = int(
            start_mark.findtext(f"{_q(ns, 'tuplet-normal')}/{_q(ns, 'tuplet-number')}")
            or "0"
        )
    except ValueError as exc:
        raise ValueError(f"连音比例无效：{entity.source_id}") from exc
    source_factors = {
        ratio_of(n, ns)
        for n in members
        if n.find(_q(ns, "time-modification")) is not None
    }
    if actual > 0 and normal > 0:
        factor = Fraction(normal, actual)
    elif shape_counts:
        factor = Fraction(shape_counts[1], shape_counts[0])
    elif len(source_factors) == 1:
        factor = next(iter(source_factors))
    else:
        raise ValueError(f"无法确定连音比例：{entity.source_id}")
    if factor <= 0 or factor == 1:
        raise ValueError(f"连音比例无效：{entity.source_id}")

    selected_marks = {mark for _, mark in selected_boundaries}
    ordered = [n for n in root.iter(_q(ns, "note")) if n in members]
    visited: set[ET.Element] = set()
    for member in ordered:
        if member in visited:
            continue
        chord = [n for n in _chord_notes(root, ns, member) if n in members]
        if not chord:
            chord = [member]
        visited.update(chord)
        note = chord[0]
        measure = _ancestor(root, note, _q(ns, "measure"))
        if measure is None:
            raise ValueError(f"连音音符缺少小节：{entity.source_id}")
        modifiers = [
            n for n in chord if n.find(_q(ns, "time-modification")) is not None
        ]
        if len({ratio_of(n, ns) for n in modifiers}) > 1:
            raise ValueError(f"和弦成员连音比例不一致：{entity.source_id}")
        mod = note.find(_q(ns, "time-modification"))
        if mod is None and modifiers:
            mod = deepcopy(modifiers[0].find(_q(ns, "time-modification")))
            _insert_note_child(
                note,
                ns,
                mod,
                {"stem", "notehead", "staff", "beam", "notations", "lyric"},
            )
        sibling = any(
            _tuplet_ids(n) - {entity.musicxml_locator}
            or any(mark not in selected_marks for mark in _tuplet_marks(n, ns))
            for n in chord
        )
        original_ratio = ratio_of(note, ns) if mod is not None else factor
        if original_ratio != factor and not sibling:
            raise ValueError(f"连音组比例与来源不一致：{entity.source_id}")
        remaining = original_ratio / factor if sibling else Fraction(1)
        if sibling and remaining == 1:
            raise ValueError(f"无法拆分重叠连音比例：{entity.source_id}")
        new_ratio = remaining * (
            Fraction(replacement[1], replacement[0]) if replacement else 1
        )
        nominal = nominal_duration(note, ns)
        if nominal is not None:
            set_duration(
                note, ns, nominal * new_ratio * _measure_divisions(root, ns, measure)
            )
        elif mod is not None:
            value = Fraction(note.findtext(_q(ns, "duration")) or "0")
            set_duration(note, ns, value * new_ratio / original_ratio)
        elif replacement is None or new_ratio != original_ratio:
            raise ValueError(f"缺少可确定的音符时值：{entity.source_id}")
        if new_ratio == 1 and replacement is None:
            if mod is not None:
                note.remove(mod)
        elif mod is not None or nominal is not None:
            if mod is None:
                mod = ET.Element(_q(ns, "time-modification"))
                _insert_note_child(
                    note,
                    ns,
                    mod,
                    {"stem", "notehead", "staff", "beam", "notations", "lyric"},
                )
            if sibling:
                removed_counts = (
                    (actual, normal) if actual > 0 and normal > 0 else shape_counts
                )
                old_actual = int(mod.findtext(_q(ns, "actual-notes")) or 0)
                old_normal = int(mod.findtext(_q(ns, "normal-notes")) or 0)
                if (
                    removed_counts is None
                    or old_actual % removed_counts[0]
                    or old_normal % removed_counts[1]
                ):
                    raise ValueError(f"无法精确拆分重叠连音数量：{entity.source_id}")
                counts = (
                    old_actual // removed_counts[0],
                    old_normal // removed_counts[1],
                )
                if replacement:
                    counts = (counts[0] * replacement[0], counts[1] * replacement[1])
                if Fraction(counts[1], counts[0]) != new_ratio:
                    raise ValueError(f"重叠连音比例不一致：{entity.source_id}")
            else:
                counts = replacement or (new_ratio.denominator, new_ratio.numerator)
            for tag, value in zip(
                ("actual-notes", "normal-notes"), counts, strict=True
            ):
                child = mod.find(_q(ns, tag))
                if child is None:
                    child = ET.SubElement(mod, _q(ns, tag))
                child.text = str(value)
        for follower in chord[1:]:
            _sync_rhythm_from_leader(follower, note, ns)
        if replacement is None:
            for item in chord:
                if not item.get("id"):
                    continue
                parts = (item.get("id") or "").split("__")
                parts = [p for p in parts if p != entity.musicxml_locator]
                if not parts:
                    parts = [entity.musicxml_locator]
                if MUSICXML_NO_IMPLICIT_TUPLET_ID not in parts:
                    parts.append(MUSICXML_NO_IMPLICIT_TUPLET_ID)
                item.set("id", "__".join(parts))
    for note, mark in selected_boundaries:
        if replacement is None:
            notations = note.find(_q(ns, "notations"))
            if notations is not None and mark in notations:
                notations.remove(mark)
        else:
            for tag, value in zip(
                ("tuplet-actual", "tuplet-normal"), replacement, strict=True
            ):
                container = mark.find(_q(ns, tag))
                if container is not None:
                    number = container.find(_q(ns, "tuplet-number"))
                    if number is not None:
                        number.text = str(value)
    return True
