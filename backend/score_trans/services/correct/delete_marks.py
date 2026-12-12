"""删除附属记号及方向，保留其他声部的节奏。"""

from __future__ import annotations

import logging
import xml.etree.ElementTree as ET

from ...domain.omr_marks import ARTICULATIONS, ORNAMENTS, PAUSES
from ...utils.warnings import localized_warning
from .edit_tuplet import _edit_tuplet
from .entity_service import CorrectableEntity
from .note_columns import _chord_notes, _matching_notes
from .note_values import _insert_note_child, _measure_divisions
from .rhythm_timeline import (
    nominal_duration,
    ratio_of,
    set_duration,
)
from .xml_locator import _ancestor, _local_name, _matching_elements, _q

logger = logging.getLogger(__name__)


# Audiveris 形状对应的 MusicXML 容器和子节点。
_SHAPE_TO_LEAF = {
    **{
        key: ("articulations", value) for key, value in (ARTICULATIONS | PAUSES).items()
    },
    **{key: ("ornaments", value) for key, value in ORNAMENTS.items()},
    "FERMATA": ("notations", "fermata"),
    "FERMATA_BELOW": ("notations", "fermata"),
    "ARPEGGIATO": ("notations", "arpeggiate"),
    "BOW_UP": ("technical", "up-bow"),
    "BOW_DOWN": ("technical", "down-bow"),
    "PLUCK_P": ("technical", "pluck"),
    "PLUCK_I": ("technical", "pluck"),
    "PLUCK_M": ("technical", "pluck"),
    "PLUCK_A": ("technical", "pluck"),
    "PEDAL_MARK": ("direction-type", "pedal"),
    "PEDAL_UP_MARK": ("direction-type", "pedal"),
}

_TAG_TO_LEAF = {
    "dynamics": ("direction-type", "dynamics"),
    "dynamic": ("direction-type", "dynamics"),
    "fingering": ("technical", "fingering"),
    "plucking": ("technical", "pluck"),
    "wedge": ("direction-type", "wedge"),
    "pedal": ("direction-type", "pedal"),
    "fermata": ("notations", "fermata"),
    "arpeggiato": ("notations", "arpeggiate"),
}


def _notation_leaf(tag: str, shape: str) -> tuple[str, str]:
    if tag in {"pause", "breath-mark", "caesura"}:
        return "articulations", "caesura" if "CAESURA" in shape else "breath-mark"
    return _TAG_TO_LEAF.get(tag) or _SHAPE_TO_LEAF.get(shape, ("", ""))


def _remove_sound_attribute(owner: ET.Element, ns: str, tag: str) -> None:
    if (
        tag not in {"dynamics", "dynamic", "wedge", "pedal"}
        or _local_name(owner.tag) != "direction"
    ):
        return
    sound = owner.find(_q(ns, "sound"))
    if sound is not None:
        sound.attrib.pop("damper-pedal" if tag == "pedal" else "dynamics", None)
        if not sound.attrib:
            owner.remove(sound)


def _remove_children(container: ET.Element, ns: str, name: str) -> bool:
    marks = container.findall(_q(ns, name))
    for mark in marks:
        container.remove(mark)
    return bool(marks)


def _remove_curve(root: ET.Element, ns: str, entity: CorrectableEntity) -> bool:
    # 导出的延音线可能沿用连线实体 ID，需同时移除播放用 tie 和排版用 tied。
    suffix = entity.musicxml_locator[2:]
    ties = {f"ts-{suffix}", f"te-{suffix}"}
    is_tie = entity.tag == "tie" or any(
        segment in ties
        for target in _matching_elements(root, entity)
        for segment in target.get(entity.musicxml_attribute, "").split("__")
    )
    names = ("tie", "tied") if is_tie else ("slur",)
    changed = False
    for note in _matching_notes(root, ns, entity):
        notations = note.find(_q(ns, "notations"))
        for container in (note, notations) if notations is not None else (note,):
            for name in names:
                changed |= _remove_children(container, ns, name)
    return changed


def _remove_dot(root: ET.Element, ns: str, entity: CorrectableEntity) -> None:
    for note in _matching_notes(root, ns, entity):
        for member in _chord_notes(root, ns, note):
            dot = member.find(_q(ns, "dot"))
            if dot is not None:
                member.remove(dot)
                _rescale_duration_after_dot_removal(root, ns, member)
                return
    localized_warning(
        logger, "warning.dot", "跳过无法定位的附点标记：%s", id=entity.source_id
    )


def _owner(
    root: ET.Element, ns: str, target: ET.Element, tag: str
) -> ET.Element | None:
    note = _ancestor(root, target, _q(ns, "note"))
    if note is not None:
        return (
            _direction_for_note(root, ns, note)
            if tag in {"dynamic", "dynamics"}
            else note
        )
    direction = _ancestor(root, target, _q(ns, "direction"))
    return direction if direction is not None else target


def _remove_leaf(
    owner: ET.Element, ns: str, tag: str, container: str, leaf: str
) -> bool:
    changed = False
    for group in list(owner.iter(_q(ns, container))):
        changed |= _remove_children(group, ns, leaf)
    if tag in {"dynamics", "dynamic"}:
        for direction_type in owner.findall(_q(ns, "direction-type")):
            if not len(direction_type):
                owner.remove(direction_type)
    _remove_sound_attribute(owner, ns, tag)
    return changed


def _remove_notation_mark(root: ET.Element, ns: str, entity: CorrectableEntity) -> None:
    """仅移除指定标记，保留同一音符或方向元素上的其他记号和文字。"""
    tag = entity.tag
    if tag == "tuplet":
        _edit_tuplet(root, ns, entity, None)
        return
    if tag == "augmentation-dot":
        _remove_dot(root, ns, entity)
        return
    if tag in {"slur", "tie"}:
        changed = _remove_curve(root, ns, entity)
    else:
        container, leaf = _notation_leaf(tag, entity.shape.upper())
        if not container:
            localized_warning(
                logger,
                "warning.deletion",
                "暂不支持删除%s标记：%s",
                tag=tag,
                id=entity.source_id,
            )
            return
        changed = False
        for target in _matching_elements(root, entity):
            owner = _owner(root, ns, target, tag)
            if owner is not None:
                changed |= _remove_leaf(owner, ns, tag, container, leaf)
    if not changed:
        localized_warning(
            logger,
            "warning.mark",
            "跳过无法定位的%s标记：%s",
            tag=tag,
            id=entity.source_id,
        )


def _direction_for_note(
    root: ET.Element,
    ns: str,
    note: ET.Element,
) -> ET.Element | None:
    """Resolve Audiveris' id-less dynamic direction from its linked note.

    Audiveris stores the dynamic Inter source id on the note provenance, but
    its current MusicXML exporter does not set an id on the generated
    ``<direction>``. The direction is emitted immediately before its linked
    note, so select the nearest preceding direction that actually contains a
    ``<dynamics>`` element.
    """
    measure = _ancestor(root, note, _q(ns, "measure"))
    if measure is None:
        return None
    children = list(measure)
    try:
        note_index = children.index(note)
    except ValueError:
        return None
    for sibling in reversed(children[:note_index]):
        if (
            sibling.tag == _q(ns, "direction")
            and sibling.find(f"{_q(ns, 'direction-type')}/{_q(ns, 'dynamics')}")
            is not None
        ):
            return sibling
    return None


def _rescale_duration_after_dot_removal(
    root: ET.Element,
    ns: str,
    note: ET.Element,
) -> None:
    """Keep MusicXML duration consistent after removing a rhythm dot.

    Audiveris writes the expanded duration (for example ``3`` for a dotted
    quarter with divisions ``2``). Removing only ``<dot/>`` would therefore
    still make the Jianpu parser infer a dotted value from the duration.
    Rescale the whole chord column from the old dot multiplier to the new one.
    """
    measure = _ancestor(root, note, _q(ns, "measure"))
    if measure is None:
        raise ValueError("无法定位附点所属小节")
    nominal = nominal_duration(note, ns)
    if nominal is None:
        raise ValueError("无法确定附点音符的记谱时值")
    duration = nominal * ratio_of(note, ns) * _measure_divisions(root, ns, measure)
    dots = len(note.findall(_q(ns, "dot")))
    for chord_note in _chord_notes(root, ns, note):
        if chord_note is not note:
            existing = chord_note.findall(_q(ns, "dot"))
            for dot in existing[dots:]:
                chord_note.remove(dot)
            for _ in range(dots - len(existing)):
                _insert_note_child(
                    chord_note,
                    ns,
                    ET.Element(_q(ns, "dot")),
                    {
                        "accidental",
                        "time-modification",
                        "stem",
                        "notehead",
                        "staff",
                        "beam",
                        "notations",
                    },
                )
        set_duration(chord_note, ns, duration)
