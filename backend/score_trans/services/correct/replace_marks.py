"""替换圆滑线、连音与演奏记号。"""

from __future__ import annotations

import logging
import xml.etree.ElementTree as ET
from collections.abc import Mapping

from ...utils.warnings import localized_warning
from .edit_tuplet import _edit_tuplet
from .entity_service import CorrectableEntity
from .note_columns import _matching_notes
from .xml_locator import _ancestor, _local_name, _matching_elements, _q

logger = logging.getLogger(__name__)


def _replace_slur_candidate(
    root: ET.Element,
    ns: str,
    entity: CorrectableEntity,
    selected_shape: str,
) -> bool:
    placement = (
        "above"
        if selected_shape.upper().endswith("_ABOVE")
        else "below"
        if selected_shape.upper().endswith("_BELOW")
        else None
    )
    changed = False
    for note in _matching_notes(root, ns, entity):
        notations = note.find(_q(ns, "notations"))
        if notations is None:
            continue
        for slur in notations.findall(_q(ns, "slur")):
            if placement:
                slur.set("placement", placement)
            else:
                slur.attrib.pop("placement", None)
            changed = True
    if not changed:
        localized_warning(
            logger, "warning.link", "跳过无法定位的连线候选 %s", id=entity.source_id
        )
    return changed


def _replace_tuplet_candidate(
    root: ET.Element, ns: str, entity: CorrectableEntity, selected_shape: str
) -> bool:
    counts = {"TUPLET_THREE": (3, 2), "TUPLET_SIX": (6, 4)}.get(selected_shape.upper())
    if counts is None:
        raise ValueError(f"暂不支持连音候选：{selected_shape}")
    return _edit_tuplet(root, ns, entity, counts)


def _replace_technical_candidate(
    root: ET.Element,
    ns: str,
    target: ET.Element,
    entity: CorrectableEntity,
    selected_shape: str,
    family: str,
) -> None:
    note = _ancestor(root, target, _q(ns, "note"))
    if note is None:
        raise ValueError(f"标记 {entity.source_id} 未定位到音符")
    technical = note.find(f"{_q(ns, 'notations')}/{_q(ns, 'technical')}")
    if technical is None:
        notations = note.find(_q(ns, "notations"))
        if notations is None:
            notations = ET.SubElement(note, _q(ns, "notations"))
        technical = ET.SubElement(notations, _q(ns, "technical"))

    shape = selected_shape.upper()
    if family == "fingering":
        if not shape.startswith("DIGIT_") or shape.removeprefix("DIGIT_") not in set(
            "012345"
        ):
            raise ValueError(f"暂不支持指法候选：{selected_shape}")
        for child in list(technical.findall(_q(ns, "fingering"))):
            technical.remove(child)
        ET.SubElement(technical, _q(ns, "fingering")).text = shape[-1]
        return
    if family == "pluck":
        pluck = {"PLUCK_P": "p", "PLUCK_I": "i", "PLUCK_M": "m", "PLUCK_A": "a"}.get(
            shape
        )
        if pluck is None:
            raise ValueError(f"暂不支持拨弦候选：{selected_shape}")
        for child in list(technical.findall(_q(ns, "pluck"))):
            technical.remove(child)
        ET.SubElement(technical, _q(ns, "pluck")).text = pluck
        return
    bow_tag = {"BOW_UP": "up-bow", "BOW_DOWN": "down-bow"}.get(shape)
    if bow_tag is None:
        raise ValueError(f"暂不支持弓法候选：{selected_shape}")
    for name in ("up-bow", "down-bow"):
        for child in list(technical.findall(_q(ns, name))):
            technical.remove(child)
    ET.SubElement(technical, _q(ns, bow_tag))


def _replace_augmentation_dot(
    root: ET.Element,
    ns: str,
    target: ET.Element,
    entity: CorrectableEntity,
    selected_shape: str,
) -> None:
    if selected_shape.upper() != "AUGMENTATION_DOT":
        raise ValueError(f"暂不支持附点候选：{selected_shape}")
    note = _ancestor(root, target, _q(ns, "note"))
    if note is None:
        raise ValueError(f"标记 {entity.source_id} 未定位到音符")
    if note.find(_q(ns, "dot")) is None:
        type_element = note.find(_q(ns, "type"))
        dot = ET.Element(_q(ns, "dot"))
        note.insert(
            list(note).index(type_element) + 1
            if type_element is not None
            else len(note),
            dot,
        )


def _replace_key_candidate(
    root: ET.Element,
    ns: str,
    target: ET.Element,
    entity: CorrectableEntity,
    selected_shape: str,
) -> None:
    if _local_name(target.tag) != "key":
        target = next(
            (node for node in target.iter() if _local_name(node.tag) == "key"),
            None,
        )
    name = selected_shape.upper()
    if target is None:
        raise ValueError(f"标记 {entity.source_id} 未定位到调号")
    if name == "KEY_CANCEL":
        fifths = 0
    elif name.startswith("KEY_SHARP_"):
        fifths = int(name.rsplit("_", 1)[1])
    elif name.startswith("KEY_FLAT_"):
        fifths = -int(name.rsplit("_", 1)[1])
    else:
        raise ValueError(f"暂不支持调号候选：{selected_shape}")
    fifths_element = target.find(_q(ns, "fifths"))
    if fifths_element is None:
        fifths_element = ET.Element(_q(ns, "fifths"))
        target.insert(0, fifths_element)
    fifths_element.text = str(fifths)


def _replace_time_candidate(
    root: ET.Element,
    ns: str,
    target: ET.Element,
    entity: CorrectableEntity,
    selected_shape: str,
) -> None:
    if _local_name(target.tag) != "time":
        target = _ancestor(root, target, _q(ns, "time"))
    if target is None:
        raise ValueError(f"标记 {entity.source_id} 未定位到拍号")
    values = {
        "COMMON_TIME": (4, 4, "common"),
        "CUT_TIME": (2, 2, "cut"),
        "TIME_FOUR_FOUR": (4, 4, None),
        "TIME_TWO_TWO": (2, 2, None),
        "TIME_TWO_FOUR": (2, 4, None),
        "TIME_THREE_FOUR": (3, 4, None),
        "TIME_FIVE_FOUR": (5, 4, None),
        "TIME_SIX_FOUR": (6, 4, None),
        "TIME_THREE_EIGHT": (3, 8, None),
        "TIME_SIX_EIGHT": (6, 8, None),
        "TIME_NINE_EIGHT": (9, 8, None),
        "TIME_TWELVE_EIGHT": (12, 8, None),
    }
    value = values.get(selected_shape.upper())
    if value is None:
        raise ValueError(f"暂不支持拍号候选：{selected_shape}")
    beats, beat_type, symbol = value
    for child in list(target):
        target.remove(child)
    target.attrib.pop("symbol", None)
    if symbol:
        target.set("symbol", symbol)
    ET.SubElement(target, _q(ns, "beats")).text = str(beats)
    ET.SubElement(target, _q(ns, "beat-type")).text = str(beat_type)


def _replace_dynamic_candidate(
    root: ET.Element,
    ns: str,
    target: ET.Element,
    entity: CorrectableEntity,
    selected_shape: str,
) -> None:
    name = selected_shape.upper()
    dynamic_names = {
        "DYNAMICS_PPP": "ppp",
        "DYNAMICS_PP": "pp",
        "DYNAMICS_P": "p",
        "DYNAMICS_MP": "mp",
        "DYNAMICS_MF": "mf",
        "DYNAMICS_F": "f",
        "DYNAMICS_FF": "ff",
        "DYNAMICS_FFF": "fff",
        "DYNAMICS_FP": "fp",
        "DYNAMICS_FZ": "fz",
        "DYNAMICS_SF": "sf",
        "DYNAMICS_SFZ": "sfz",
        "SF": "sf",
        "SFZ": "sfz",
    }
    tag = dynamic_names.get(name)
    if tag is None:
        raise ValueError(f"暂不支持力度记号候选：{selected_shape}")
    direction = (
        target
        if _local_name(target.tag) == "direction"
        else _ancestor(root, target, _q(ns, "direction"))
    )
    if direction is None:
        note = _ancestor(root, target, _q(ns, "note"))
        measure = _ancestor(root, note, _q(ns, "measure")) if note is not None else None
        if measure is None:
            raise ValueError(f"标记 {entity.source_id} 未定位到力度记号容器")
        direction = ET.Element(_q(ns, "direction"))
        measure.insert(list(measure).index(note), direction)
    for direction_type in list(direction.findall(_q(ns, "direction-type"))):
        for dynamics in list(direction_type.findall(_q(ns, "dynamics"))):
            direction_type.remove(dynamics)
        if not list(direction_type):
            direction.remove(direction_type)
    direction_type = ET.Element(_q(ns, "direction-type"))
    children = list(direction)
    insert_at = next(
        (
            index
            for index, child in enumerate(children)
            if _local_name(child.tag) != "direction-type"
        ),
        len(children),
    )
    direction.insert(insert_at, direction_type)
    dynamics = ET.SubElement(direction_type, _q(ns, "dynamics"))
    ET.SubElement(dynamics, _q(ns, tag))


def _replace_wedge_candidate(
    root: ET.Element,
    ns: str,
    entity: CorrectableEntity,
    selected_shape: str,
) -> bool:
    wedge_type = {"CRESCENDO": "crescendo", "DIMINUENDO": "diminuendo"}.get(
        selected_shape.upper()
    )
    if wedge_type is None:
        raise ValueError(f"暂不支持渐强/渐弱候选：{selected_shape}")
    directions = [
        item
        for item in _matching_elements(root, entity)
        if _local_name(item.tag) == "direction"
    ]
    wedges = [
        wedge for direction in directions for wedge in direction.iter(_q(ns, "wedge"))
    ]
    if not wedges:
        localized_warning(
            logger,
            "warning.wedge",
            "跳过无法定位的力度渐变候选 %s",
            id=entity.source_id,
        )
        return False
    for wedge in wedges:
        if wedge.get("type") != "stop":
            wedge.set("type", wedge_type)
    return True


def _replace_pedal_candidate(
    root: ET.Element,
    ns: str,
    target: ET.Element | None,
    entity: CorrectableEntity,
    selected_shape: str,
    entities: Mapping[str, CorrectableEntity],
) -> bool:
    pedal_type = {"PEDAL_MARK": "start", "PEDAL_UP_MARK": "stop"}.get(
        selected_shape.upper()
    )
    if pedal_type is None:
        raise ValueError(f"暂不支持踏板候选：{selected_shape}")
    direction = (
        target
        if target is not None and _local_name(target.tag) == "direction"
        else _ancestor(root, target, _q(ns, "direction"))
        if target is not None
        else None
    )
    pedal = (
        next((item for item in direction.iter(_q(ns, "pedal"))), None)
        if direction is not None
        else None
    )
    if pedal is None:
        return _insert_pedal_candidate(root, ns, entity, selected_shape, entities)
    pedal.set("type", pedal_type)
    sound = direction.find(_q(ns, "sound"))
    if sound is not None:
        sound.set("damper-pedal", "yes" if pedal_type == "start" else "no")
    return True


def _insert_pedal_candidate(
    root: ET.Element,
    ns: str,
    entity: CorrectableEntity,
    selected_shape: str,
    entities: Mapping[str, CorrectableEntity],
) -> bool:
    """Insert a pedal direction near its score position when Audiveris omitted it.

    Some Audiveris scores retain a pedal Inter in the OMR graph and export it in
    the link map, but omit its MusicXML direction. Anchor the replacement to the
    nearest mapped note on the same staff so the selected recognition reaches
    the regenerated score instead of silently becoming a no-op.
    """
    pedal_type = {"PEDAL_MARK": "start", "PEDAL_UP_MARK": "stop"}.get(
        selected_shape.upper()
    )
    if pedal_type is None:
        raise ValueError(f"暂不支持踏板候选：{selected_shape}")

    anchors: list[tuple[float, ET.Element, ET.Element]] = []
    center_x = entity.bounds[0] + entity.bounds[2] / 2
    for source_entity in entities.values():
        if source_entity.tag != "head" or (
            entity.staff and source_entity.staff != entity.staff
        ):
            continue
        for target_note in _matching_notes(root, ns, source_entity):
            measure = _ancestor(root, target_note, _q(ns, "measure"))
            if measure is not None:
                note_x = source_entity.bounds[0] + source_entity.bounds[2] / 2
                anchors.append((abs(note_x - center_x), target_note, measure))

    if not anchors:
        localized_warning(
            logger,
            "warning.pedal",
            "跳过无法定位的踏板候选 %s：没有同谱表音符锚点",
            id=entity.source_id,
        )
        return False
    _, note, measure = min(anchors, key=lambda item: item[0])
    direction = ET.Element(_q(ns, "direction"))
    direction_type = ET.SubElement(direction, _q(ns, "direction-type"))
    pedal = ET.SubElement(direction_type, _q(ns, "pedal"), {"type": pedal_type})
    pedal.set("line", "no")
    sound = ET.SubElement(direction, _q(ns, "sound"))
    sound.set("damper-pedal", "yes" if pedal_type == "start" else "no")
    measure.insert(list(measure).index(note), direction)
    return True


def _replace_notation_candidate(
    root: ET.Element,
    ns: str,
    target: ET.Element,
    entity: CorrectableEntity,
    selected_shape: str,
    family: str,
) -> None:
    note = _ancestor(root, target, _q(ns, "note"))
    if note is None:
        raise ValueError(f"标记 {entity.source_id} 未定位到音符")
    notations = note.find(_q(ns, "notations"))
    if notations is None:
        notations = ET.SubElement(note, _q(ns, "notations"))
    if family == "fermata":
        for old in list(notations.findall(_q(ns, "fermata"))):
            notations.remove(old)
        fermata = ET.SubElement(notations, _q(ns, "fermata"))
        fermata.set("type", "inverted" if "BELOW" in selected_shape else "upright")
        return

    if family == "arpeggiato":
        for old in list(notations.findall(_q(ns, "arpeggiate"))):
            notations.remove(old)
        if selected_shape.upper() != "ARPEGGIATO":
            raise ValueError(f"暂不支持琶音候选：{selected_shape}")
        ET.SubElement(notations, _q(ns, "arpeggiate"))
        return

    if family == "pause":
        parent_tag = "articulations"
        mapping = {"BREATH_MARK": "breath-mark", "CAESURA": "caesura"}
        tag = mapping.get(selected_shape.upper())
        if tag is None:
            raise ValueError(f"暂不支持停顿记号候选：{selected_shape}")
        container = notations.find(_q(ns, parent_tag))
        if container is None:
            container = ET.SubElement(notations, _q(ns, parent_tag))
        for old_name in ("breath-mark", "caesura"):
            for child in list(container.findall(_q(ns, old_name))):
                container.remove(child)
        ET.SubElement(container, _q(ns, tag))
        return

    if family == "articulation":
        parent_tag = "articulations"
        mapping = {
            "STACCATO": "staccato",
            "STACCATO_BELOW": "staccato",
            "STACCATISSIMO": "staccatissimo",
            "ACCENT": "accent",
            "STRONG_ACCENT": "strong-accent",
            "TENUTO": "tenuto",
            "MARCATO": "strong-accent",
            "MARCATO_BELOW": "strong-accent",
        }
    else:
        parent_tag = "ornaments"
        mapping = {
            "TR": "trill-mark",
            "MORDENT": "mordent",
            "MORDENT_INVERTED": "inverted-mordent",
            "TURN": "turn",
            "TURN_INVERTED": "inverted-turn",
            "TURN_UP": "turn",
            "TURN_SLASH": "turn",
        }
    tag = mapping.get(selected_shape.upper())
    if tag is None:
        raise ValueError(f"暂不支持记号候选：{selected_shape}")
    container = notations.find(_q(ns, parent_tag))
    if container is None:
        container = ET.SubElement(notations, _q(ns, parent_tag))
    # Replace only the articulation/ornament represented by this entity. A note
    # may legitimately carry several marks from the same container (for example
    # accent + staccato), so clearing the container would delete unrelated data.
    previous_tag = mapping.get(entity.shape.upper())
    if previous_tag is not None:
        previous = container.find(_q(ns, previous_tag))
        if previous is not None:
            container.remove(previous)
    ET.SubElement(container, _q(ns, tag))
