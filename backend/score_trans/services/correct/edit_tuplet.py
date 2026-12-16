"""校验完整的连音成员后，以精确比例调整时值。"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from copy import deepcopy
from dataclasses import dataclass
from fractions import Fraction

from ...domain.notation.constants import MUSICXML_NO_IMPLICIT_TUPLET_ID
from .entity_service import CorrectableEntity
from .note_columns import _chord_notes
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
from .tuplet_members import (
    Boundary,
    TupletGroup,
    _tuplet_ids,
    _tuplet_marks,
    locate_tuplet,
)
from .xml_locator import _ancestor, _q


@dataclass(frozen=True, slots=True)
class _TupletEdit:
    entity: CorrectableEntity
    factor: Fraction
    counts: tuple[int, int] | None
    replacement: tuple[int, int] | None
    marks: frozenset[ET.Element]


def _resolve_edit(
    group: TupletGroup,
    ns: str,
    entity: CorrectableEntity,
    replacement: tuple[int, int] | None,
) -> _TupletEdit:
    start_mark = group.boundaries[0][1]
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
        for n in group.members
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

    counts = (actual, normal) if actual > 0 and normal > 0 else shape_counts
    return _TupletEdit(
        entity,
        factor,
        counts,
        replacement,
        frozenset(mark for _, mark in group.boundaries),
    )


def _nested_counts(
    mod: ET.Element, ns: str, edit: _TupletEdit, new_ratio: Fraction
) -> tuple[int, int]:
    """重叠连音按原始数量精确拆分，约分后的分数会丢失嵌套层次。"""
    removed_counts = edit.counts
    entity, replacement = edit.entity, edit.replacement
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

    return counts


def _update_modifier(
    note: ET.Element,
    ns: str,
    mod: ET.Element | None,
    edit: _TupletEdit,
    new_ratio: Fraction,
    *,
    sibling: bool,
    has_nominal: bool,
) -> None:
    replacement = edit.replacement
    if new_ratio == 1 and replacement is None:
        if mod is not None:
            note.remove(mod)
    elif mod is not None or has_nominal:
        if mod is None:
            mod = ET.Element(_q(ns, "time-modification"))
            _insert_note_child(
                note,
                ns,
                mod,
                {"stem", "notehead", "staff", "beam", "notations", "lyric"},
            )
        if sibling:
            counts = _nested_counts(mod, ns, edit, new_ratio)
        else:
            counts = replacement or (new_ratio.denominator, new_ratio.numerator)
        for tag, value in zip(("actual-notes", "normal-notes"), counts, strict=True):
            child = mod.find(_q(ns, tag))
            if child is None:
                child = ET.SubElement(mod, _q(ns, tag))
            child.text = str(value)


def _adjust_chord(
    root: ET.Element, ns: str, chord: list[ET.Element], edit: _TupletEdit
) -> None:
    entity, factor, replacement = edit.entity, edit.factor, edit.replacement
    note = chord[0]
    measure = _ancestor(root, note, _q(ns, "measure"))
    if measure is None:
        raise ValueError(f"连音音符缺少小节：{entity.source_id}")
    modifiers = [n for n in chord if n.find(_q(ns, "time-modification")) is not None]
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
        or any(mark not in edit.marks for mark in _tuplet_marks(n, ns))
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

    _update_modifier(
        note, ns, mod, edit, new_ratio, sibling=sibling, has_nominal=nominal is not None
    )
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


def _update_boundaries(
    ns: str, selected_boundaries: list[Boundary], replacement: tuple[int, int] | None
) -> None:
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


def _edit_tuplet(
    root: ET.Element,
    ns: str,
    entity: CorrectableEntity,
    replacement: tuple[int, int] | None,
) -> bool:
    """先验证整组来源与比例，再按和弦更新时值，最后同步起止记号。"""
    group = locate_tuplet(root, ns, entity)
    edit = _resolve_edit(group, ns, entity, replacement)
    members = group.members
    ordered = [n for n in root.iter(_q(ns, "note")) if n in members]
    visited: set[ET.Element] = set()
    for member in ordered:
        if member in visited:
            continue
        chord = [n for n in _chord_notes(root, ns, member) if n in members]
        if not chord:
            chord = [member]
        visited.update(chord)

        _adjust_chord(root, ns, chord, edit)
    _update_boundaries(ns, group.boundaries, replacement)
    return True
