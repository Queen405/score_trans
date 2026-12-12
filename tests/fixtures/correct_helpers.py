from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import replace

from score_trans.services.correct.entity_service import (
    CorrectableEntity,
)


def _entity(
    source_id: str,
    tag: str,
    locator: str,
    *,
    inter_id: str = "1",
) -> CorrectableEntity:
    return CorrectableEntity(
        source_id=source_id,
        inter_id=inter_id,
        sheet_index=1,
        tag=tag,
        shape=tag.upper(),
        grade=0.9,
        bounds=(10, 20, 30, 40),
        is_structural=tag in {"clef", "time-whole", "time-custom", "key"},
        musicxml_attribute="id",
        musicxml_locator=locator,
        hit_path="M10 20h30v40z",
    )


def _candidate_entity(
    source_id: str,
    tag: str,
    locator: str,
    shape: str,
    alternative: str,
) -> CorrectableEntity:
    return replace(
        _entity(source_id, tag, locator),
        shape=shape,
        candidates=(
            (shape, 0.8, "audiveris_shape_classifier"),
            (alternative, 0.7, "audiveris_shape_classifier"),
        ),
    )


def _pitch(note: ET.Element) -> tuple[str, int]:
    pitch = note.find("pitch")
    assert pitch is not None
    return pitch.findtext("step", ""), int(pitch.findtext("octave", "0"))
