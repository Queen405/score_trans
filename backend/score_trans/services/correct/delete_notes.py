"""处理音符删除、休止替代和连音边界转移。"""

from __future__ import annotations

import xml.etree.ElementTree as ET

from .entity_service import CorrectableEntity
from .note_values import _sync_rhythm_from_leader
from .tuplet_members import _tuplet_ids, _tuplet_marks
from .xml_locator import _local_name, _parent, _q, _target_note


def _replace_note_head_with_rest(
    root: ET.Element,
    ns: str,
    entity: CorrectableEntity,
) -> None:
    note = _target_note(root, ns, entity)
    if note is None:
        return
    measure = _parent(root, note)
    if measure is None:
        raise ValueError(f"音符 {entity.source_id} 缺少小节容器")
    siblings = list(measure)
    index = siblings.index(note)
    next_note = siblings[index + 1] if index + 1 < len(siblings) else None
    is_chord_member = note.find(_q(ns, "chord")) is not None
    has_chord_follower = (
        next_note is not None
        and next_note.tag == _q(ns, "note")
        and next_note.find(_q(ns, "chord")) is not None
    )
    if is_chord_member:
        measure.remove(note)
        return
    if has_chord_follower:
        chord_marker = next_note.find(_q(ns, "chord"))
        if chord_marker is not None:
            next_note.remove(chord_marker)
        _sync_rhythm_from_leader(next_note, note, ns)
        old_notations = note.find(_q(ns, "notations"))
        if old_notations is not None:
            marks = old_notations.findall(_q(ns, "tuplet"))
            if marks:
                new_notations = next_note.find(_q(ns, "notations"))
                if new_notations is None:
                    new_notations = ET.SubElement(next_note, _q(ns, "notations"))
                for mark in marks:
                    if not any(
                        t.attrib == mark.attrib
                        for t in new_notations.findall(_q(ns, "tuplet"))
                    ):
                        new_notations.append(mark)
        measure.remove(note)
        return

    if note.find(_q(ns, "grace")) is not None:
        measure.remove(note)
        return
    pitch = note.find(_q(ns, "pitch"))
    if pitch is None:
        raise ValueError(f"标记 {entity.source_id} 对应的音符没有音高")
    pitch_index = list(note).index(pitch)
    note.remove(pitch)
    for notations in note.findall(_q(ns, "notations")):
        for child in list(notations):
            if _local_name(child.tag) != "tuplet":
                notations.remove(child)
    for child_name in ("accidental", "tie", "beam", "stem", "notehead", "lyric"):
        for child in list(note.findall(_q(ns, child_name))):
            note.remove(child)
    note.insert(pitch_index, ET.Element(_q(ns, "rest")))
    note.attrib.pop("print-object", None)


def _remove_note(root: ET.Element, ns: str, entity: CorrectableEntity) -> None:
    note = _target_note(root, ns, entity)
    if note is None:
        return
    parent = _parent(root, note)
    if parent is None:
        raise ValueError(f"音符 {entity.source_id} 缺少小节容器")
    _move_deleted_tuplet_boundaries(root, ns, note)
    parent.remove(note)


def _move_deleted_tuplet_boundaries(
    root: ET.Element, ns: str, note: ET.Element
) -> None:
    marks = _tuplet_marks(note, ns)
    if not marks:
        return
    ids = _tuplet_ids(note)
    if len(ids) != 1:
        raise ValueError("待删除休止符所在连音组边界无法安全确认")
    locator = next(iter(ids))
    members = [n for n in root.iter(_q(ns, "note")) if locator in _tuplet_ids(n)]
    index = members.index(note)
    for mark in marks:
        candidates = (
            members[index + 1 :]
            if mark.get("type") == "start"
            else members[:index][::-1]
        )
        if not candidates:
            # If all members disappear, the spanner disappears with them.
            if len(members) == 1:
                continue
            raise ValueError("删除休止符后无法确认连音组边界")
        target = candidates[0]
        notations = target.find(_q(ns, "notations"))
        if notations is None:
            notations = ET.SubElement(target, _q(ns, "notations"))
        if not any(
            t.attrib == mark.attrib for t in notations.findall(_q(ns, "tuplet"))
        ):
            notations.append(mark)


def _remove_accidental(root: ET.Element, ns: str, entity: CorrectableEntity) -> None:
    note = _target_note(root, ns, entity)
    if note is None:
        return
    if entity.score_kind == "onnx":
        parts = note.get("id", "").split("__")
        note.set("id", "__".join(s for s in parts if s != entity.musicxml_locator))
    accidental = note.find(_q(ns, "accidental"))
    if accidental is not None:
        note.remove(accidental)
    pitch = note.find(_q(ns, "pitch"))
    alter = pitch.find(_q(ns, "alter")) if pitch is not None else None
    if pitch is not None and alter is not None:
        pitch.remove(alter)
