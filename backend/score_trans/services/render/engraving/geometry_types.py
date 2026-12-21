"""音符、装饰音和文字相对于事件起点的墨迹框。"""

from __future__ import annotations

from dataclasses import dataclass

from ....models.score import Event, JianpuPitch
from .fonts import FontFace
from .style import PublicationStyle

# SMuFL dynamics, drawn with the Bravura face already bundled with the renderer.
_DYNAMIC_GLYPHS = {
    "p": "\ue520",
    "pp": "\ue52b",
    "ppp": "\ue52a",
    "pppp": "\ue529",
    "mp": "\ue52c",
    "mf": "\ue52d",
    "f": "\ue522",
    "ff": "\ue52f",
    "fff": "\ue530",
    "ffff": "\ue531",
    "fp": "\ue534",
    "fz": "\ue535",
    "sf": "\ue536",
    "sfp": "\ue537",
    "sfz": "\ue539",
    "rfz": "\ue53c",
}


@dataclass(frozen=True, slots=True)
class InkBox:
    """A rectangle in coordinates relative to an event anchor."""

    left: float
    top: float
    right: float
    bottom: float

    @property
    def width(self) -> float:
        return max(0.0, self.right - self.left)

    @property
    def height(self) -> float:
        return max(0.0, self.bottom - self.top)

    def union(self, other: InkBox) -> InkBox:
        return InkBox(
            min(self.left, other.left),
            min(self.top, other.top),
            max(self.right, other.right),
            max(self.bottom, other.bottom),
        )


@dataclass(frozen=True, slots=True)
class VisualPart:
    role: str
    ink_box: InkBox


@dataclass(frozen=True, slots=True)
class EventLayout:
    ink_box: InkBox
    parts: tuple[VisualPart, ...]


@dataclass(frozen=True, slots=True)
class DynamicLayout:
    glyph: str
    size: float
    font: FontFace
    scale_x: float
    x_offset: float
    baseline: float
    ink_box: InkBox


@dataclass(frozen=True, slots=True)
class PitchLayout:
    pitch: JianpuPitch
    y: float
    note_box: InkBox
    accidental_box: InkBox | None
    octave_boxes: tuple[InkBox, ...]
    chorded: bool = False


def _chord_box(box: InkBox, style: PublicationStyle) -> InkBox:
    """Apply the publication chord profile to a regular relative ink box."""
    return InkBox(
        box.left * style.chord_scale_x,
        box.top * style.chord_scale_y,
        box.right * style.chord_scale_x,
        box.bottom * style.chord_scale_y,
    )


def _chorded(event: Event) -> bool:
    return len(event.pitches) > 1


def _chord_rhythm_scale(event: Event, style: PublicationStyle) -> float:
    return style.chord_rhythm_scale if _chorded(event) else 1.0


@dataclass(frozen=True, slots=True)
class MarkLayout:
    mark_id: str
    role: str
    x: float
    y: float
    ink_box: InkBox
    content_height: float | None = None


@dataclass(frozen=True, slots=True)
class GraceNoteLayout:
    event: Event
    row: PitchLayout
    x: float


@dataclass(frozen=True, slots=True)
class GraceLayout:
    notes: tuple[GraceNoteLayout, ...]
    style: PublicationStyle
    offset_x: float
    baseline: float
    rhythm_box: InkBox
    connector_points: tuple[
        tuple[float, float],
        tuple[float, float],
        tuple[float, float],
        tuple[float, float],
    ]
    connector_stroke_width: float
    ink_box: InkBox
