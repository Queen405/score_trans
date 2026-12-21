from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class BoundingBox(BaseModel):
    x: float
    y: float
    width: float
    height: float


class MusicXmlLocator(BaseModel):
    attribute: str = "id"
    contains: str


class SourceMeasureLocator(BaseModel):
    part_id: str
    number: str


class ShapeCandidate(BaseModel):
    shape: str
    score: float
    score_kind: str


class AttentionTarget(BaseModel):
    shape: str
    weight: float
    x: int
    y: int


class LocatedMark(BaseModel):
    source_id: str
    inter_id: int
    shape: str
    grade: float
    bounds: BoundingBox
    attention: list[AttentionTarget] = Field(default_factory=list)
    low_confidence: bool = False
    hit_path: str


class InspectionMark(LocatedMark):
    target_ids: list[str] = Field(default_factory=list)


class SourceElement(LocatedMark):
    musicxml_locator: MusicXmlLocator
    measure: SourceMeasureLocator | None = None
    candidates: list[ShapeCandidate] = Field(default_factory=list)


class SourceMapSheet(BaseModel):
    sheet_index: int
    width: int
    height: int
    overlay_file: str
    inspections: list[InspectionMark] = Field(default_factory=list)
    elements: list[SourceElement] = Field(default_factory=list)
    glyphs: list["SourceGlyph"] = Field(default_factory=list)


class SourceGlyph(BaseModel):
    glyph_id: str
    shape_candidates: list[ShapeCandidate] = Field(default_factory=list)
    bounds: BoundingBox
    hit_path: str
    suspicious: bool = False
    tag: str = "unrecognized-head"
    shape: str = "UNKNOWN"
    grade: float = 0.0
    inter_id: str | None = None
    staff: str | None = None
    pitch: float | None = None
    measure: SourceMeasureLocator | None = None


class SourceMap(BaseModel):
    recognizer: str = "audiveris"
    release: str = ""
    device: str = ""
    positions: list[tuple[int, str, float, float]] = Field(default_factory=list)
    version: Literal[3] = 3
    sheets: list[SourceMapSheet] = Field(default_factory=list)


class TextAnchor(BaseModel):
    source_id: str
    start_utf16: int
    end_utf16: int
    role: str
    valid: bool = True


class TextPlacementAnchor(BaseModel):
    kind: Literal[
        "source_element",
        "score_start",
        "score_end",
        "source_relative",
    ]
    source_id: str | None = None
    relative_y: float | None = None
    offset_x: float = 0.0
    offset_y: float = 0.0
    mapping_confidence: float | None = None


class SourceTextAttachment(BaseModel):
    id: str
    text: str
    role: str = "other"
    source_bbox: BoundingBox | None = None
    font_size: float | None = None
    ocr_confidence: float | None = None
    anchor: TextPlacementAnchor


class RenderedTextBlock(BaseModel):
    id: str
    source_page_index: int
    source_attachment_id: str
    text: str
    role: str = "other"
    bbox: BoundingBox
    font_size: float | None = None
    anchor: TextPlacementAnchor
