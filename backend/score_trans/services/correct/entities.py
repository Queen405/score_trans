from __future__ import annotations
from dataclasses import dataclass
from ...models.provenance.schemas import (
    AttentionTarget,
)


STRUCTURAL_TAGS: frozenset[str] = frozenset(
    {"clef", "time-whole", "time-custom", "key"}
)


DELETABLE_TAGS: frozenset[str] = frozenset(
    {
        "clef",
        "time-whole",
        "time-custom",
        "key",
        "head",
        "rest",
        "alter",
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
    }
)


@dataclass(frozen=True, slots=True)
class CorrectableEntity:
    source_id: str
    inter_id: str
    sheet_index: int
    tag: str
    shape: str
    grade: float
    bounds: tuple[int, int, int, int]
    is_structural: bool
    musicxml_attribute: str
    musicxml_locator: str
    hit_path: str
    candidates: tuple[tuple[str, float, str], ...] = ()
    staff: str | None = None
    pitch: float | None = None
    part_id: str | None = None
    measure_number: str | None = None
    attention: tuple[AttentionTarget, ...] = ()
    low_confidence: bool = False
    score_kind: str = "audiveris_inter_grade"


@dataclass(frozen=True, slots=True)
class CorrectableGlyph:
    glyph_id: str
    bounds: tuple[int, int, int, int]
    hit_path: str
    candidates: tuple[tuple[str, float, str], ...]
    tag: str
    shape: str
    grade: float
    inter_id: str | None = None
    staff: str | None = None
    pitch: float | None = None
    part_id: str | None = None
    measure_number: str | None = None


@dataclass(frozen=True, slots=True)
class CorrectableSheet:
    sheet_index: int
    width: int
    height: int
    entities: tuple[CorrectableEntity, ...]
    suspicious_glyphs: tuple[CorrectableGlyph, ...] = ()
