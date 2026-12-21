"""按相邻谱号和生效范围修正谱号与音高。"""

from __future__ import annotations

import logging
import xml.etree.ElementTree as ET
from collections.abc import Mapping

from ...utils.warnings import localized_warning
from .clef_transform import transform_pitch
from .entity_service import CorrectableEntity
from .xml_locator import (
    _ancestor,
    _local_name,
    _parent,
    _q,
    _single_matching_element,
    _target_note,
)

logger = logging.getLogger(__name__)


def _replace_clef_candidate(
    root: ET.Element,
    ns: str,
    target: ET.Element | None,
    entity: CorrectableEntity,
    selected_shape: str,
    entities: Mapping[str, CorrectableEntity],
) -> bool:
    if target is not None and _local_name(target.tag) != "clef":
        target = _ancestor(root, target, _q(ns, "clef"))
    properties = _clef_properties(selected_shape)
    if properties is None:
        raise ValueError(f"暂不支持谱号候选：{selected_shape}")
    if target is None:
        anchor = _nearest_clef_anchor(root, ns, entity, entities)
        if anchor is None:
            localized_warning(
                logger,
                "warning.clef",
                "跳过无法定位的谱号候选 %s：没有同谱表音符锚点",
                id=entity.source_id,
            )
            return False
        old_properties = _clef_properties(entity.shape)
        if old_properties is None:
            raise ValueError(f"无法读取原谱号：{entity.shape}")
        xml_staff_number = anchor.findtext(_q(ns, "staff"), "1").strip()
        target = _insert_clef(root, ns, anchor, xml_staff_number, *properties)
        old_sign, old_line, old_octave = old_properties
    else:
        old_sign, old_line, old_octave = _clef_value(target, ns)
    measure = _ancestor(root, target, _q(ns, "measure"))
    part = _ancestor(root, target, _q(ns, "part"))
    if measure is None or part is None:
        raise ValueError(f"谱号 {entity.source_id} 缺少 MusicXML 上下文")
    new_sign, new_line, new_octave = properties
    target.find(_q(ns, "sign")).text = new_sign
    target.find(_q(ns, "line")).text = str(new_line)
    octave_element = target.find(_q(ns, "clef-octave-change"))
    if new_octave:
        if octave_element is None:
            octave_element = ET.SubElement(target, _q(ns, "clef-octave-change"))
        octave_element.text = str(new_octave)
    elif octave_element is not None:
        target.remove(octave_element)
    if (old_sign, old_line, old_octave) != (new_sign, new_line, new_octave):
        staff_number = target.get("number", "1")
        next_system = _next_system_measure(part, measure, ns)
        if next_system is not None and not _measure_has_clef(
            next_system, ns, staff_number
        ):
            _insert_clef(
                root,
                ns,
                next_system,
                staff_number,
                old_sign,
                old_line,
                old_octave,
            )
        _transform_notes_until_next_clef(
            part,
            measure,
            ns,
            staff_number,
            old_sign,
            old_line,
            new_sign,
            new_line,
            old_octave,
            new_octave,
        )
    return True


def _nearest_clef_anchor(
    root: ET.Element,
    ns: str,
    entity: CorrectableEntity,
    entities: Mapping[str, CorrectableEntity],
) -> ET.Element | None:
    clef_x = entity.bounds[0] + entity.bounds[2] / 2
    clef_y = entity.bounds[1] + entity.bounds[3] / 2
    anchors: list[tuple[float, ET.Element]] = []
    for candidate in entities.values():
        if candidate.tag != "head" or (
            entity.staff and candidate.staff != entity.staff
        ):
            continue
        note = _target_note(root, ns, candidate)
        if note is None:
            continue
        note_x = candidate.bounds[0] + candidate.bounds[2] / 2
        note_y = candidate.bounds[1] + candidate.bounds[3] / 2
        horizontal = note_x - clef_x
        if horizontal < 0 or abs(note_y - clef_y) > 2 * max(1, entity.bounds[3]):
            continue
        anchors.append((abs(note_y - clef_y) * 3 + horizontal * 0.1, note))
    return min(anchors, key=lambda item: item[0])[1] if anchors else None


def _insert_clef(
    root: ET.Element,
    ns: str,
    anchor: ET.Element,
    staff_number: str,
    sign: str,
    line: int,
    octave_change: int,
) -> ET.Element:
    measure = (
        anchor
        if _local_name(anchor.tag) == "measure"
        else _ancestor(root, anchor, _q(ns, "measure"))
    )
    if measure is None:
        raise ValueError("谱号锚点缺少小节")
    attributes = measure.find(_q(ns, "attributes"))
    if attributes is None:
        attributes = ET.Element(_q(ns, "attributes"))
        children = list(measure)
        first_music = next(
            (
                index
                for index, child in enumerate(children)
                if _local_name(child.tag) in {"note", "backup", "forward"}
            ),
            len(children),
        )
        measure.insert(first_music, attributes)
    clef = ET.Element(_q(ns, "clef"), {"number": staff_number})
    ET.SubElement(clef, _q(ns, "sign")).text = sign
    ET.SubElement(clef, _q(ns, "line")).text = str(line)
    if octave_change:
        ET.SubElement(clef, _q(ns, "clef-octave-change")).text = str(octave_change)
    attributes.append(clef)
    return clef


def _next_system_measure(
    part: ET.Element,
    current_measure: ET.Element,
    ns: str,
) -> ET.Element | None:
    measures = list(part.findall(_q(ns, "measure")))
    try:
        index = measures.index(current_measure)
    except ValueError:
        return None
    return next(
        (
            measure
            for measure in measures[index + 1 :]
            if any(
                print_element.get("new-system") == "yes"
                for print_element in measure.findall(_q(ns, "print"))
            )
        ),
        None,
    )


def _measure_has_clef(measure: ET.Element, ns: str, staff_number: str) -> bool:
    attributes = measure.find(_q(ns, "attributes"))
    return attributes is not None and any(
        clef.get("number", "1") == staff_number
        for clef in attributes.findall(_q(ns, "clef"))
    )


def _clef_properties(shape: str) -> tuple[str, int, int] | None:
    name = shape.upper()
    if "PERCUSSION_CLEF" in name:
        sign, line = "percussion", 2
    elif "G_CLEF" in name:
        sign, line = "G", 2
    elif "F_CLEF" in name:
        sign, line = "F", 4
    elif "C_CLEF" in name:
        sign, line = "C", 3
    else:
        return None
    octave = 1 if name.endswith("8VA") else -1 if name.endswith("8VB") else 0
    return sign, line, octave


def _delete_attribute_element(
    root: ET.Element,
    entity: CorrectableEntity,
    expected_local_name: str,
) -> None:
    target = _single_matching_element(root, entity)
    if target is None:
        return
    if _local_name(target.tag) != expected_local_name:
        target = next(
            (
                candidate
                for candidate in target.iter()
                if _local_name(candidate.tag) == expected_local_name
            ),
            None,
        )
    if target is None or _local_name(target.tag) != expected_local_name:
        raise ValueError(f"标记 {entity.source_id} 未定位到 {expected_local_name}")
    parent = _parent(root, target)
    if parent is None:
        raise ValueError(f"标记 {entity.source_id} 缺少 MusicXML 父节点")
    parent.remove(target)


def _delete_clef_with_pitch_transform(
    root: ET.Element,
    ns: str,
    entity: CorrectableEntity,
) -> None:
    target = _single_matching_element(root, entity)
    if target is None:
        return
    if _local_name(target.tag) != "clef":
        target = _ancestor(root, target, _q(ns, "clef"))
    if target is None:
        raise ValueError(f"标记 {entity.source_id} 未定位到谱号")

    attributes = _parent(root, target)
    measure = _ancestor(root, target, _q(ns, "measure"))
    part = _ancestor(root, target, _q(ns, "part"))
    if attributes is None or measure is None or part is None:
        raise ValueError(f"谱号 {entity.source_id} 缺少 MusicXML 上下文")

    old_sign, old_line, old_octave_change = _clef_value(target, ns)
    staff_number = target.get("number", "1")
    new_sign, new_line, new_octave_change = _previous_clef(
        part, measure, target, ns, staff_number
    )
    attributes.remove(target)
    if (old_sign, old_line, old_octave_change) != (
        new_sign,
        new_line,
        new_octave_change,
    ):
        _transform_notes_until_next_clef(
            part,
            measure,
            ns,
            staff_number,
            old_sign,
            old_line,
            new_sign,
            new_line,
            old_octave_change,
            new_octave_change,
        )


def _clef_value(clef: ET.Element, ns: str) -> tuple[str, int, int]:
    sign = clef.findtext(_q(ns, "sign"), "G").strip()
    line_text = clef.findtext(_q(ns, "line"), "2").strip()
    octave_change = clef.findtext(_q(ns, "clef-octave-change"), "0").strip()
    return sign, int(line_text), int(octave_change)


def _previous_clef(
    part: ET.Element,
    target_measure: ET.Element,
    target: ET.Element,
    ns: str,
    staff_number: str,
) -> tuple[str, int, int]:
    previous: tuple[str, int, int] = ("G", 2, 0)
    for measure in part.findall(_q(ns, "measure")):
        attributes = measure.find(_q(ns, "attributes"))
        if attributes is not None:
            for clef in attributes.findall(_q(ns, "clef")):
                if clef is target:
                    return previous
                if clef.get("number", "1") == staff_number:
                    previous = _clef_value(clef, ns)
        if measure is target_measure:
            return previous
    return previous


def _transform_notes_until_next_clef(
    part: ET.Element,
    start_measure: ET.Element,
    ns: str,
    staff_number: str,
    old_sign: str,
    old_line: int,
    new_sign: str,
    new_line: int,
    old_octave_change: int,
    new_octave_change: int,
) -> None:
    active = False
    for measure in part.findall(_q(ns, "measure")):
        if measure is start_measure:
            active = True
        if not active:
            continue
        if measure is not start_measure:
            attributes = measure.find(_q(ns, "attributes"))
            if attributes is not None and any(
                clef.get("number", "1") == staff_number
                for clef in attributes.findall(_q(ns, "clef"))
            ):
                return
        for note in measure.findall(_q(ns, "note")):
            if note.findtext(_q(ns, "staff"), "1").strip() != staff_number:
                continue
            pitch = note.find(_q(ns, "pitch"))
            if pitch is None:
                continue
            step = pitch.find(_q(ns, "step"))
            octave = pitch.find(_q(ns, "octave"))
            alter = pitch.find(_q(ns, "alter"))
            if step is None or octave is None or not step.text or not octave.text:
                continue
            new_step, new_alter, new_octave = transform_pitch(
                step.text.strip(),
                float(alter.text) if alter is not None and alter.text else 0.0,
                int(octave.text),
                old_sign,
                old_line,
                new_sign,
                new_line,
                old_octave_change,
                new_octave_change,
            )
            step.text = new_step
            octave.text = str(new_octave)
            if alter is not None:
                alter.text = str(new_alter)
