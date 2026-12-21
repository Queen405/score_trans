"""把未导出的候选符号定位到小节和音符列。"""

from __future__ import annotations

import logging
import re
import xml.etree.ElementTree as ET
from collections.abc import Mapping

from ...utils.warnings import localized_warning
from .entity_service import CorrectableEntity, CorrectableGlyph
from .insert_notes import (
    _insert_note_at_glyph_position,
    _prepare_measure_for_pitch_insertion,
)
from .note_columns import (
    _AnchorContext,
    _chord_notes,
    _Column,
    _column_tolerance,
    _xml_staff,
    _xml_voice,
)
from .note_values import (
    _duration_value,
    _measure_divisions,
    _notehead_type,
    _rest_type,
    _shift_diatonic_pitch,
    _unique_note_id,
)
from .xml_locator import _ancestor, _local_name, _q, _single_matching_element

logger = logging.getLogger(__name__)


def _located_glyph_measure(
    root: ET.Element, ns: str, glyph: CorrectableGlyph
) -> ET.Element | None:
    """Resolve the measure assigned by Audiveris, without geometric guessing."""
    if glyph.measure_number is None:
        return None
    parts = root.findall(_q(ns, "part"))
    if glyph.part_id is not None:
        parts = [part for part in parts if part.get("id") == glyph.part_id]
    elif len(parts) != 1:
        raise ValueError(f"标记 {glyph.glyph_id} 缺少目标声部信息，请重新识别")
    measures = [
        measure
        for part in parts
        for measure in part.findall(_q(ns, "measure"))
        if measure.get("number") == glyph.measure_number
    ]
    if len(measures) != 1:
        raise ValueError(
            f"标记 {glyph.glyph_id} 无法定位到小节 {glyph.measure_number}，"
            "请重新识别后再应用"
        )
    return measures[0]


def _inserted_glyph_anchor(
    glyph: CorrectableGlyph, note: ET.Element, measure: ET.Element
) -> tuple[CorrectableEntity, ET.Element, ET.Element]:
    sheet_match = re.match(r"^s(\d+):", glyph.glyph_id)
    entity = CorrectableEntity(
        source_id=glyph.glyph_id,
        inter_id=glyph.inter_id or glyph.glyph_id,
        sheet_index=int(sheet_match.group(1)) if sheet_match else 1,
        tag="head",
        shape=glyph.shape,
        grade=glyph.grade,
        bounds=glyph.bounds,
        is_structural=False,
        musicxml_attribute="id",
        musicxml_locator=f"n-{glyph.glyph_id.replace(':', '-')}",
        hit_path=glyph.hit_path,
        candidates=glyph.candidates,
        staff=glyph.staff,
        pitch=glyph.pitch,
        part_id=glyph.part_id,
        measure_number=glyph.measure_number,
    )
    return entity, note, measure


def _insert_glyph_note(
    root: ET.Element,
    ns: str,
    glyph: CorrectableGlyph,
    selected_shape: str,
    entities: Mapping[str, CorrectableEntity],
    inserted_anchors: list[tuple[CorrectableEntity, ET.Element, ET.Element]],
) -> tuple[CorrectableEntity, ET.Element, ET.Element] | None:
    note_type = _notehead_type(selected_shape)
    if note_type is None:
        raise ValueError(f"未识别符号暂不支持该候选：{selected_shape}")
    if glyph.staff is None or glyph.pitch is None:
        raise ValueError(f"无法确定未识别符号 {glyph.glyph_id} 所在的谱表音高")

    located_measure = _located_glyph_measure(root, ns, glyph)
    context = _glyph_note_context(
        root,
        ns,
        glyph,
        entities,
        inserted_anchors,
        require_pitch=True,
        located_measure=located_measure,
    )
    nearest_entity = context.nearest_entity
    nearest_note = context.nearest_note
    measure = context.measure
    pitch_element = nearest_note.find(_q(ns, "pitch"))
    step_element = (
        pitch_element.find(_q(ns, "step")) if pitch_element is not None else None
    )
    octave_element = (
        pitch_element.find(_q(ns, "octave")) if pitch_element is not None else None
    )
    if step_element is None or octave_element is None or not step_element.text:
        raise ValueError(f"附近音符缺少可用音高：{nearest_entity.source_id}")
    target_step, target_octave = _shift_diatonic_pitch(
        step_element.text,
        int(octave_element.text or "4"),
        round(nearest_entity.pitch - glyph.pitch),
    )

    divisions = _measure_divisions(root, ns, measure)
    note = ET.Element(_q(ns, "note"))
    note.set("id", _unique_note_id(root, glyph.glyph_id))
    pitch = ET.SubElement(note, _q(ns, "pitch"))
    ET.SubElement(pitch, _q(ns, "step")).text = target_step
    ET.SubElement(pitch, _q(ns, "octave")).text = str(target_octave)
    ET.SubElement(note, _q(ns, "duration")).text = str(
        divisions * {"quarter": 1, "half": 2, "whole": 4}[note_type]
    )
    ET.SubElement(note, _q(ns, "voice")).text = context.voice
    ET.SubElement(note, _q(ns, "type")).text = note_type
    ET.SubElement(note, _q(ns, "staff")).text = context.staff

    has_multiple_voices = any(
        _local_name(child.tag) in {"backup", "forward"} for child in measure
    )
    if located_measure is not None and not has_multiple_voices:
        _prepare_measure_for_pitch_insertion(root, ns, measure)
    placement = _insert_note_at_glyph_position(
        root, ns, measure, note, context, merge_into_chord=True
    )
    if placement.startswith("skipped"):
        localized_warning(
            logger, "warning.unsafe", "未写入无法安全定位的候选：%s", id=glyph.glyph_id
        )
        return None
    return _inserted_glyph_anchor(glyph, note, measure)


def _insert_glyph_rest(
    root: ET.Element,
    ns: str,
    glyph: CorrectableGlyph,
    selected_shape: str,
    entities: Mapping[str, CorrectableEntity],
    inserted_anchors: list[tuple[CorrectableEntity, ET.Element, ET.Element]],
) -> bool:
    note_type = _rest_type(selected_shape)
    if note_type is None:
        raise ValueError(f"未识别休止符暂不支持该候选：{selected_shape}")
    context = _glyph_note_context(
        root,
        ns,
        glyph,
        entities,
        inserted_anchors,
        require_pitch=False,
        located_measure=_located_glyph_measure(root, ns, glyph),
    )
    nearest_note = context.nearest_note
    measure = context.measure
    divisions = _measure_divisions(root, ns, measure)
    note = ET.Element(_q(ns, "note"))
    note.set("id", _unique_note_id(root, glyph.glyph_id))
    ET.SubElement(note, _q(ns, "rest"))
    ET.SubElement(note, _q(ns, "duration")).text = str(
        divisions * _duration_value(note_type)
    )
    voice = nearest_note.find(_q(ns, "voice"))
    if voice is not None:
        ET.SubElement(note, _q(ns, "voice")).text = voice.text
    ET.SubElement(note, _q(ns, "type")).text = note_type
    staff = nearest_note.find(_q(ns, "staff"))
    if staff is not None:
        ET.SubElement(note, _q(ns, "staff")).text = staff.text
    placement = _insert_note_at_glyph_position(
        root, ns, measure, note, context, merge_into_chord=False
    )
    if placement.startswith("skipped"):
        localized_warning(
            logger,
            "warning.rest",
            "未写入无法安全定位的休止符候选：%s",
            id=glyph.glyph_id,
        )
        return False
    return True


def _glyph_note_context(
    root: ET.Element,
    ns: str,
    glyph: CorrectableGlyph,
    entities: Mapping[str, CorrectableEntity],
    inserted_anchors: list[tuple[CorrectableEntity, ET.Element, ET.Element]],
    *,
    require_pitch: bool,
    located_measure: ET.Element | None = None,
) -> _AnchorContext:
    anchors: list[tuple[CorrectableEntity, ET.Element, ET.Element]] = []
    for entity in entities.values():
        if entity.tag != "head":
            continue
        # glyph.staff 未知时不按谱表过滤，靠 y 距离兜底（旧数据常见）
        if glyph.staff is not None and entity.staff != glyph.staff:
            continue
        if require_pitch and entity.pitch is None:
            continue
        target = _single_matching_element(root, entity)
        note = _ancestor(root, target, _q(ns, "note")) if target is not None else None
        measure = _ancestor(root, note, _q(ns, "measure")) if note is not None else None
        if note is not None and measure is not None:
            anchors.append((entity, note, measure))
    # Newly inserted heads are real anchors for subsequent selections. This is
    # what lets a completely missed chord grow from its first inserted head.
    for entity, note, measure in inserted_anchors:
        if glyph.staff is not None and entity.staff != glyph.staff:
            continue
        if require_pitch and entity.pitch is None:
            continue
        if _ancestor(root, note, _q(ns, "measure")) is measure:
            anchors.append((entity, note, measure))
    if not anchors:
        raise ValueError(f"附近没有可用于插入符号的已识别音符：{glyph.glyph_id}")

    gx, gy, gw, gh = glyph.bounds
    glyph_x = gx + gw / 2
    glyph_y = gy + gh / 2

    def distance(item: tuple[CorrectableEntity, ET.Element, ET.Element]) -> float:
        entity = item[0]
        return (
            abs(entity.bounds[0] + entity.bounds[2] / 2 - glyph_x)
            + abs(entity.bounds[1] + entity.bounds[3] / 2 - glyph_y) * 1.5
        )

    nearest_entity, nearest_note, nearest_measure = min(anchors, key=distance)
    measure = located_measure if located_measure is not None else nearest_measure
    same_measure_anchors = [item for item in anchors if item[2] is measure]

    # 同一小节内的和弦列：以组首 entity 的中心为准，followers 的 bounds 可能有位移
    groups: dict[int, tuple[ET.Element, ET.Element, CorrectableEntity]] = {}
    for entity, note, anchor_measure in same_measure_anchors:
        group = _chord_notes(root, ns, note)
        head, tail = group[0], group[-1]
        key = id(head)
        if key not in groups or note is head:
            groups[key] = (head, tail, entity)

    columns = [
        _Column(
            center=float(entity.bounds[0]) + entity.bounds[2] / 2,
            head=head,
            tail=tail,
            voice=_xml_voice(ns, head),
            staff=_xml_staff(ns, head),
        )
        for head, tail, entity in groups.values()
    ]
    local_reference = (
        min(same_measure_anchors, key=distance)[1] if same_measure_anchors else None
    )
    voice = (
        _xml_voice(ns, local_reference)
        if local_reference is not None
        else "1"
        if located_measure is not None
        else _xml_voice(ns, nearest_note)
    )
    staff = glyph.staff or (_xml_staff(ns, local_reference or nearest_note))
    return _AnchorContext(
        anchors=anchors,
        columns=columns,
        nearest_entity=nearest_entity,
        nearest_note=nearest_note,
        measure=measure,
        glyph_x=glyph_x,
        glyph_y=glyph_y,
        tolerance=_column_tolerance(same_measure_anchors, columns),
        voice=voice,
        staff=staff,
        explicit_measure=located_measure is not None,
    )
