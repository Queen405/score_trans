from __future__ import annotations

from dataclasses import dataclass, field

from ..score import JianpuScore
from ..syntax.schemas import SyntaxDiagnostic


@dataclass(slots=True)
class LiveMeasureSelection:
    score: JianpuScore
    initial_measure_number: int
    warnings: list[SyntaxDiagnostic] = field(default_factory=list)


@dataclass(slots=True)
class LiveDocumentMeasure:
    """One measure slice that can be rendered and edited in place."""

    index: int
    part_index: int
    page_index: int
    part_name: str
    measure_index: int
    measure_number: int
    source_start: int
    source_end: int
    raw_text: str
    score: JianpuScore
    error: SyntaxDiagnostic | None = None
    warnings: list[SyntaxDiagnostic] = field(default_factory=list)


@dataclass(slots=True)
class LiveDocumentSegment:
    """A part/page slice with its surrounding source text."""

    index: int
    part_index: int
    page_index: int
    part_name: str
    title: str
    target_key: str
    beats: int
    beat_type: int
    tempo: int | None
    header_start: int
    header_end: int
    header_text: str
    tail_start: int
    tail_end: int
    tail_text: str
    error: SyntaxDiagnostic | None = None
    measures: list[LiveDocumentMeasure] = field(default_factory=list)
    score: JianpuScore | None = None
