"""从原始 MusicXML 重放删除和候选选择，统一处理节奏修复。"""

from __future__ import annotations

import logging
import xml.etree.ElementTree as ET
from collections.abc import Mapping

from ...models.score import DocumentState
from ...utils.safe_xml import safe_xml_fromstring
from ...utils.warnings import localized_warning
from .delete_marks import _remove_notation_mark
from .delete_notes import _remove_accidental, _remove_note, _replace_note_head_with_rest
from .edit_clef import (
    _delete_attribute_element,
    _delete_clef_with_pitch_transform,
    _replace_clef_candidate,
)
from .entity_service import CorrectableEntity, CorrectableGlyph
from .insert_glyph import _insert_glyph_note, _insert_glyph_rest
from .note_columns import _chord_notes
from .note_values import (
    _insert_note_child,
    _musicxml_notehead_style,
    _notehead_type,
    _replace_alter_candidate,
    _replace_note_type_and_duration,
    _replace_rest_candidate,
    _sync_rhythm_from_leader,
)
from .replace_marks import (
    _replace_augmentation_dot,
    _replace_dynamic_candidate,
    _replace_key_candidate,
    _replace_notation_candidate,
    _replace_pedal_candidate,
    _replace_slur_candidate,
    _replace_technical_candidate,
    _replace_time_candidate,
    _replace_tuplet_candidate,
    _replace_wedge_candidate,
)
from .rhythm_timeline import (
    rhythm_edit,
)
from .xml_locator import (
    _ancestor,
    _detect_namespace,
    _matching_elements,
    _q,
    _serialize,
    _single_matching_element,
)

logger = logging.getLogger(__name__)


def apply_deletions(
    original_musicxml: str,
    deleted_source_ids: list[str],
    entities: Mapping[str, CorrectableEntity],
    glyphs: Mapping[str, CorrectableGlyph] | None = None,
    *,
    document_state: DocumentState | None = None,
) -> str:
    root = safe_xml_fromstring(
        original_musicxml.encode("utf-8"),
        allow_musicxml_doctype=True,
    )
    ns = _detect_namespace(root)

    glyph_index = glyphs or {}
    unknown = [
        source_id
        for source_id in deleted_source_ids
        if source_id not in entities and source_id not in glyph_index
    ]
    if unknown:
        raise ValueError(f"无法定位待删除标记：{', '.join(unknown)}")

    priority = {"tuplet": 0, "augmentation-dot": 1}
    for source_id in sorted(
        dict.fromkeys(deleted_source_ids),
        key=lambda sid: priority.get(entities[sid].tag, 2) if sid in entities else 2,
    ):
        # A loose glyph has no MusicXML node until a candidate is inserted.
        # Recording its deletion suppresses that candidate insertion in the UI;
        # there is therefore nothing to patch in the base MusicXML here.
        entity = entities.get(source_id)
        if entity is None:
            continue
        with rhythm_edit(
            root,
            ns,
            enabled=entity.tag in {"head", "rest", "augmentation-dot", "tuplet"},
            document_state=document_state,
        ):
            if entity.tag == "clef":
                _delete_clef_with_pitch_transform(root, ns, entity)
            elif entity.tag in {"time-whole", "time-custom"}:
                _delete_attribute_element(root, entity, "time")
            elif entity.tag == "key":
                _delete_attribute_element(root, entity, "key")
            elif entity.tag == "head":
                _replace_note_head_with_rest(root, ns, entity)
            elif entity.tag == "rest":
                _remove_note(root, ns, entity)
            elif entity.tag == "alter":
                _remove_accidental(root, ns, entity)
            elif entity.tag in {
                "dynamics",
                "dynamic",
                "articulation",
                "ornament",
                "fermata",
                "pause",
                "breath-mark",
                "caesura",
                "slur",
                "tie",
                "tuplet",
                "fingering",
                "plucking",
                "bow",
                "arpeggiato",
                "augmentation-dot",
                "wedge",
                "pedal",
            }:
                _remove_notation_mark(root, ns, entity)
            else:  # Defensive: entity_service must never expose unsupported tags.
                raise ValueError(f"不支持删除的标记类型：{entity.tag}")

    return _serialize(root, ns)


def apply_candidate_selections(
    original_musicxml: str,
    selections: Mapping[str, str],
    entities: Mapping[str, CorrectableEntity],
    glyphs: Mapping[str, CorrectableGlyph] | None = None,
    applied_out: dict[str, str] | None = None,
    *,
    document_state: DocumentState | None = None,
) -> str:
    """Apply selected classifications and insert notes selected from loose glyphs.

    Notehead class changes also update MusicXML type and duration so the
    regenerated Jianpu reflects the chosen quarter/half/whole-note value. The
    correction intentionally does not validate measure rhythm.

    Selections that actually reach the MusicXML are collected into
    ``applied_out``, so a phantom locator cannot be reported as applied.
    """
    applied: dict[str, str] = {}
    if not selections:
        return original_musicxml
    root = safe_xml_fromstring(
        original_musicxml.encode("utf-8"), allow_musicxml_doctype=True
    )
    ns = _detect_namespace(root)
    glyph_index = glyphs or {}
    inserted_anchors: list[tuple[CorrectableEntity, ET.Element, ET.Element]] = []
    for source_id, selected_shape in selections.items():
        entity = entities.get(source_id)
        with rhythm_edit(
            root,
            ns,
            enabled=entity is None or entity.tag in {"head", "rest", "tuplet"},
            document_state=document_state,
        ):
            if entity is None:
                glyph = glyph_index.get(source_id)
                if glyph is None:
                    raise ValueError(f"无法定位待应用候选：{source_id}")
                candidates = {shape for shape, _score, _kind in glyph.candidates}
                if selected_shape not in candidates:
                    raise ValueError(
                        f"标记 {source_id} 不包含候选形状：{selected_shape}"
                    )
                inserted = None
                if glyph.tag == "rest":
                    if not _insert_glyph_rest(
                        root, ns, glyph, selected_shape, entities, inserted_anchors
                    ):
                        continue
                else:
                    inserted = _insert_glyph_note(
                        root, ns, glyph, selected_shape, entities, inserted_anchors
                    )
                    if inserted is None:
                        continue
                    inserted_anchors.append(inserted)
                applied[source_id] = selected_shape
                continue
            candidates = {shape for shape, _score, _kind in entity.candidates}
            if selected_shape not in candidates:
                raise ValueError(f"标记 {source_id} 不包含候选形状：{selected_shape}")
            if entity.tag in {"head", "rest"} and not _matching_elements(root, entity):
                inserted = _insert_unexported_entity(
                    root, ns, entity, selected_shape, entities, inserted_anchors
                )
                if isinstance(inserted, tuple):
                    inserted_anchors.append(inserted)
                elif inserted is None or inserted is False:
                    continue
                applied[source_id] = selected_shape
                continue
            if _apply_entity_candidate(root, ns, entity, selected_shape, entities):
                applied[source_id] = selected_shape
            else:
                localized_warning(
                    logger,
                    "warning.unapplied",
                    "候选未写入 MusicXML，计为未应用：%s",
                    id=source_id,
                )
    if applied_out is not None:
        applied_out.update(applied)
    return _serialize(root, ns)


def _insert_unexported_entity(
    root: ET.Element,
    ns: str,
    entity: CorrectableEntity,
    selected_shape: str,
    entities: Mapping[str, CorrectableEntity],
    inserted_anchors: list[tuple[CorrectableEntity, ET.Element, ET.Element]],
) -> tuple[CorrectableEntity, ET.Element, ET.Element] | bool | None:
    """Add a source-map note/rest that Audiveris omitted from exported MusicXML."""
    glyph = CorrectableGlyph(
        glyph_id=entity.source_id,
        bounds=entity.bounds,
        hit_path=entity.hit_path,
        candidates=entity.candidates,
        tag=entity.tag,
        shape=entity.shape,
        grade=entity.grade,
        inter_id=entity.inter_id,
        staff=entity.staff,
        pitch=entity.pitch,
        part_id=entity.part_id,
        measure_number=entity.measure_number,
    )
    if entity.tag == "rest":
        return _insert_glyph_rest(
            root, ns, glyph, selected_shape, entities, inserted_anchors
        )
    return _insert_glyph_note(
        root, ns, glyph, selected_shape, entities, inserted_anchors
    )


def _apply_entity_candidate(
    root: ET.Element,
    ns: str,
    entity: CorrectableEntity,
    selected_shape: str,
    entities: Mapping[str, CorrectableEntity],
) -> bool:
    if entity.tag == "slur":
        return _replace_slur_candidate(root, ns, entity, selected_shape)
    if entity.tag == "tuplet":
        return _replace_tuplet_candidate(root, ns, entity, selected_shape)
    if entity.tag == "wedge":
        return _replace_wedge_candidate(root, ns, entity, selected_shape)
    if entity.tag == "pedal":
        target = _single_matching_element(root, entity)
        return _replace_pedal_candidate(
            root, ns, target, entity, selected_shape, entities
        )
    target = _single_matching_element(root, entity)
    if target is None and entity.tag != "clef":
        localized_warning(
            logger, "warning.candidate", "跳过无法定位的候选：%s", id=entity.source_id
        )
        return False
    if entity.tag == "head":
        current_note_type = _notehead_type(entity.shape)
        selected_type = _notehead_type(selected_shape)
        if selected_type is None:
            raise ValueError(f"暂不支持音符头候选：{selected_shape}")
        note = _ancestor(root, target, _q(ns, "note"))
        if note is None:
            raise ValueError(f"标记 {entity.source_id} 未定位到音符")
        notehead_style = _musicxml_notehead_style(selected_shape)
        notehead = note.find(_q(ns, "notehead"))
        if notehead_style == "normal":
            if notehead is not None:
                note.remove(notehead)
        else:
            if notehead is None:
                notehead = ET.Element(_q(ns, "notehead"))
                _insert_note_child(
                    note,
                    ns,
                    notehead,
                    {
                        "notehead-text",
                        "staff",
                        "beam",
                        "notations",
                        "lyric",
                        "play",
                        "listen",
                    },
                )
            notehead.text = notehead_style
        # Audiveris stores chord members as separate MusicXML notes, while the
        # Jianpu converter reads one duration for the chord. A selected head
        # therefore changes the duration of the whole chord event, including
        # when the clicked head is a <chord/> follower. Preserve the existing
        # MusicXML rhythm when only the head style changes within the same
        # filled/hollow/whole duration family.
        if current_note_type != selected_type:
            chord = _chord_notes(root, ns, note)
            leader = chord[0]
            existing_type = leader.findtext(_q(ns, "type")) or current_note_type
            _replace_note_type_and_duration(
                root, leader, ns, existing_type, selected_type
            )
            for chord_note in chord[1:]:
                _sync_rhythm_from_leader(chord_note, leader, ns)
        return True
    if entity.tag == "rest":
        _replace_rest_candidate(root, ns, target, entity, selected_shape)
        return True
    if entity.tag == "alter":
        _replace_alter_candidate(root, ns, target, entity, selected_shape)
        return True
    if entity.tag == "clef":
        return _replace_clef_candidate(
            root, ns, target, entity, selected_shape, entities
        )
    if entity.tag == "key":
        _replace_key_candidate(root, ns, target, entity, selected_shape)
        return True
    if entity.tag in {"time-whole", "time-custom"}:
        _replace_time_candidate(root, ns, target, entity, selected_shape)
        return True
    if entity.tag in {"dynamics", "dynamic"}:
        _replace_dynamic_candidate(root, ns, target, entity, selected_shape)
        return True
    if entity.tag == "articulation":
        _replace_notation_candidate(
            root, ns, target, entity, selected_shape, "articulation"
        )
        return True
    if entity.tag == "ornament":
        _replace_notation_candidate(
            root, ns, target, entity, selected_shape, "ornament"
        )
        return True
    if entity.tag == "fermata":
        _replace_notation_candidate(root, ns, target, entity, selected_shape, "fermata")
        return True
    if entity.tag in {"pause", "breath-mark", "caesura"}:
        _replace_notation_candidate(root, ns, target, entity, selected_shape, "pause")
        return True
    if entity.tag == "fingering":
        _replace_technical_candidate(
            root, ns, target, entity, selected_shape, "fingering"
        )
        return True
    if entity.tag == "plucking":
        _replace_technical_candidate(root, ns, target, entity, selected_shape, "pluck")
        return True
    if entity.tag == "bow":
        _replace_technical_candidate(root, ns, target, entity, selected_shape, "bow")
        return True
    if entity.tag == "arpeggiato":
        _replace_notation_candidate(
            root, ns, target, entity, selected_shape, "arpeggiato"
        )
        return True
    if entity.tag == "augmentation-dot":
        _replace_augmentation_dot(root, ns, target, entity, selected_shape)
        return True
    raise ValueError(f"暂不支持该标记的候选替换：{entity.tag}")
