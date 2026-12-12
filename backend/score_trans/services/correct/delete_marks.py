"""删除附属记号及方向，保留其他声部的节奏。"""

from __future__ import annotations

import logging
import xml.etree.ElementTree as ET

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


def _remove_notation_mark(root: ET.Element, ns: str, entity: CorrectableEntity) -> None:
    """Remove only the MusicXML mark represented by an OMR entity.

    Source ids for note-attached marks are carried by their enclosing note;
    direction marks carry them on the direction itself. Keep sibling marks,
    note content, and direction text intact.
    """
    tag = entity.tag
    targets = _matching_elements(root, entity)

    if tag in {"slur", "tie", "tuplet"}:
        notes = _matching_notes(root, ns, entity)
        if tag == "tuplet":
            _edit_tuplet(root, ns, entity, None)
            return
        locator_suffix = entity.musicxml_locator[2:]
        is_tie = tag == "tie" or (
            tag == "slur"
            and any(
                segment in {f"ts-{locator_suffix}", f"te-{locator_suffix}"}
                for target in targets
                for segment in target.get(entity.musicxml_attribute, "").split("__")
            )
        )
        names = {
            "slur": ("tie", "tied") if is_tie else ("slur",),
            "tie": ("tie", "tied"),
            "tuplet": ("tuplet",),
        }[tag]
        changed = False
        for note in notes:
            notations = note.find(_q(ns, "notations"))
            for container in (note, notations) if notations is not None else (note,):
                for name in names:
                    for mark in list(container.findall(_q(ns, name))):
                        container.remove(mark)
                        changed = True
        if not changed:
            logger.warning("跳过无法定位的%s标记：%s", tag, entity.source_id)
        return

    if tag == "augmentation-dot":
        notes = _matching_notes(root, ns, entity)
        for note in notes:
            for member in _chord_notes(root, ns, note):
                dot = member.find(_q(ns, "dot"))
                if dot is not None:
                    member.remove(dot)
                    _rescale_duration_after_dot_removal(root, ns, member)
                    return
        logger.warning("跳过无法定位的附点标记：%s", entity.source_id)
        return

    # Map Audiveris Inter types to the MusicXML leaf that encodes the same mark.
    shape = entity.shape.upper()
    shape_to_leaf = {
        "STACCATO": (("articulations",), "staccato"),
        "STACCATO_BELOW": (("articulations",), "staccato"),
        "STACCATISSIMO": (("articulations",), "staccatissimo"),
        "ACCENT": (("articulations",), "accent"),
        "STRONG_ACCENT": (("articulations",), "strong-accent"),
        "TENUTO": (("articulations",), "tenuto"),
        "MARCATO": (("articulations",), "strong-accent"),
        "MARCATO_BELOW": (("articulations",), "strong-accent"),
        "TR": (("ornaments",), "trill-mark"),
        "MORDENT": (("ornaments",), "mordent"),
        "MORDENT_INVERTED": (("ornaments",), "inverted-mordent"),
        "TURN": (("ornaments",), "turn"),
        "TURN_INVERTED": (("ornaments",), "inverted-turn"),
        "TURN_UP": (("ornaments",), "turn"),
        "TURN_SLASH": (("ornaments",), "turn"),
        "BREATH_MARK": (("articulations",), "breath-mark"),
        "CAESURA": (("articulations",), "caesura"),
        "FERMATA": (("notations",), "fermata"),
        "FERMATA_BELOW": (("notations",), "fermata"),
        "ARPEGGIATO": (("notations",), "arpeggiate"),
        "BOW_UP": (("technical",), "up-bow"),
        "BOW_DOWN": (("technical",), "down-bow"),
        "PLUCK_P": (("technical",), "pluck"),
        "PLUCK_I": (("technical",), "pluck"),
        "PLUCK_M": (("technical",), "pluck"),
        "PLUCK_A": (("technical",), "pluck"),
        "PEDAL_MARK": (("direction-type",), "pedal"),
        "PEDAL_UP_MARK": (("direction-type",), "pedal"),
    }
    if tag in {"dynamics", "dynamic"}:
        containers, leaf = ("direction-type",), "dynamics"
    elif tag == "fingering":
        containers, leaf = ("technical",), "fingering"
    elif tag == "plucking":
        containers, leaf = ("technical",), "pluck"
    elif tag == "wedge":
        containers, leaf = ("direction-type",), "wedge"
    elif tag == "pedal":
        containers, leaf = ("direction-type",), "pedal"
    elif tag == "fermata":
        containers, leaf = ("notations",), "fermata"
    elif tag in {"pause", "breath-mark", "caesura"}:
        containers = ("articulations",)
        leaf = "caesura" if "CAESURA" in shape else "breath-mark"
    elif tag == "arpeggiato":
        containers, leaf = ("notations",), "arpeggiate"
    else:
        containers, leaf = shape_to_leaf.get(shape, ((), ""))
        if not containers:
            logger.warning("暂不支持删除%s标记：%s", tag, entity.source_id)
            return

    changed = False
    for target in targets:
        # For direction-based entities target is normally the direction itself;
        # for note-based marks it is the note id or a nested element.
        owners = [target]
        note = _ancestor(root, target, _q(ns, "note"))
        direction = _ancestor(root, target, _q(ns, "direction"))
        if note is not None:
            if tag in {"dynamics", "dynamic"}:
                dynamic_direction = _direction_for_note(root, ns, note)
                owners = [dynamic_direction] if dynamic_direction is not None else []
            else:
                owners = [note]
        elif direction is not None:
            owners = [direction]
        for owner in owners:
            for container_name in containers:
                containers_found = (
                    [owner]
                    if _local_name(owner.tag) == container_name
                    else list(owner.iter(_q(ns, container_name)))
                )
                for container in containers_found:
                    for mark in list(container.findall(_q(ns, leaf))):
                        container.remove(mark)
                        changed = True
            if tag in {"dynamics", "dynamic"}:
                for direction_type in list(owner.findall(_q(ns, "direction-type"))):
                    if not list(direction_type):
                        owner.remove(direction_type)
                if _local_name(owner.tag) == "direction":
                    sound = owner.find(_q(ns, "sound"))
                    if sound is not None:
                        sound.attrib.pop("dynamics", None)
                        if not sound.attrib:
                            owner.remove(sound)
            if tag == "pedal" and _local_name(owner.tag) == "direction":
                sound = owner.find(_q(ns, "sound"))
                if sound is not None:
                    sound.attrib.pop("damper-pedal", None)
                    if not sound.attrib:
                        owner.remove(sound)
            if tag == "wedge" and _local_name(owner.tag) == "direction":
                sound = owner.find(_q(ns, "sound"))
                if sound is not None:
                    sound.attrib.pop("dynamics", None)
                    if not sound.attrib:
                        owner.remove(sound)
    if not changed:
        logger.warning("跳过无法定位的%s标记：%s", tag, entity.source_id)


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
