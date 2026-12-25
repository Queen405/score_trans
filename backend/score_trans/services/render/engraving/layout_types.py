"""排版过程中的谱行、谱表、跨行记号及绘制锚点。所有距离使用场景坐标。"""

from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction
from typing import Literal

from ....domain.score.voices import (
    LaneKey,
)
from ....models.score import (
    Event,
    Measure,
)
from .geometry_types import PitchLayout
from .scene import BBox, PublicationScene, SceneNode
from .spacing import (
    MeasureSpacing,
)
from .style import NOTATION_STROKE_SCALE

_PitchOverrides = dict[tuple[LaneKey, Fraction], tuple[PitchLayout, ...]]


_MEASURE_ATTRIBUTE_INSET = 8.0


# jpFun proportions, in units of the thin barline stroke.
_BARLINE_THICK_RATIO = 2.6


_BARLINE_GAP_RATIO = 1.8


_REPEAT_DOT_RADIUS_RATIO = 0.8


_REPEAT_START_DOT_OFFSET = 6.7


_REPEAT_END_DOT_OFFSET = 7.5


_SPANNER_STROKE = 1.8 * NOTATION_STROKE_SCALE


_TUPLET_STROKE = 1.4 * NOTATION_STROKE_SCALE


_TUPLET_NUMBER_SHEAR = -0.2


_STAFF_BRACKET_HOOK_RISE = 0.83


_STAFF_BRACKET_HOOK_WIDTH = 2.83


_STAFF_BRACKET_CONNECTOR_INSET = 0.67


_STAFF_BRACE_WIDTH = 0.35


_STAFF_BRACE_GAP = 0.12


@dataclass(slots=True)
class MeasureRange:
    source_page_index: int
    start_measure_number: int | None
    end_measure_number: int | None


@dataclass(slots=True)
class PublicationPage:
    svg: str
    scene: PublicationScene
    measure_ranges: list[MeasureRange]
    note_index_start: int | None = None
    note_index_end: int | None = None
    note_group_start: int | None = None
    note_group_end: int | None = None
    playback_start_tick: int | None = None
    playback_end_tick: int | None = None


@dataclass(slots=True)
class _Cell:
    index: int
    measures: list[Measure | None]
    width: float
    forced_system: bool = False
    forced_page: bool = False
    minimum_width: float = 0.0
    spacing: MeasureSpacing | None = None
    attributes: dict[int, tuple[str, ...]] = field(default_factory=dict)
    tempo_change: bool = False
    edge_left: float = 0.0
    edge_right: float = 0.0
    collapsed_before: int = 0

    @property
    def source_index(self) -> int:
        return self.index + self.collapsed_before


@dataclass(slots=True)
class _PartLayout:
    offset: float = 0.0
    lanes: dict[LaneKey, float] = field(default_factory=dict)
    bar_top: float = 14.0
    bar_bottom: float = 69.0
    height: float = 92.0
    text_offset: float = 0.0
    # Per-verse baseline offsets relative to the measure text origin (text_y),
    # shared by every measure of one part in the same system row.
    lyric_baselines: dict[int, float] = field(default_factory=dict)
    top_ink: float = 14.0
    ending_bracket_offset: float = 22.0
    repeat_number_baselines: dict[int, float] = field(default_factory=dict)
    tempo_baseline: float = -9.0
    attributes: dict[int, tuple[tuple[str, float], ...]] = field(default_factory=dict)
    pitch_overrides: dict[int, _PitchOverrides] = field(default_factory=dict)
    name: _PartLabel | None = None
    end_bar_sections: tuple[tuple[float, float], ...] = ()
    ordinary_bar_span: tuple[float, float] | None = None


@dataclass(frozen=True, slots=True)
class _PartLabel:
    text: str
    size: float
    above: tuple[tuple[str, float], ...] = ()
    above_left: float = 0.0


@dataclass(frozen=True, slots=True)
class _SystemVerticalMetrics:
    """Vertical envelope around the first part's primary note baseline."""

    baseline_offset: float
    above: float
    below: float


@dataclass(frozen=True, slots=True)
class _PageHeaders:
    first: tuple[SceneNode, ...] = ()
    continuation: tuple[SceneNode, ...] = ()


@dataclass(slots=True)
class _System:
    cells: list[_Cell]
    widths: list[float]
    height: float
    force_page_before: bool = False
    parts: list[_PartLayout] = field(default_factory=list)
    top_reserve: float = 0.0
    vertical: _SystemVerticalMetrics | None = None
    continuing_spanners: set[tuple[int, str]] = field(default_factory=set)


@dataclass(slots=True)
class _Anchor:
    x: float
    y: float
    bbox: BBox
    event: Event
    continuation_start: bool = False
    notation_boxes: tuple[BBox, ...] = ()
    staccato_group: SceneNode | None = None
    attachment_top: float | None = None
    pitch_rows: tuple[PitchLayout, ...] | None = None
    onset: Fraction | None = None
    tie_end: Fraction | None = None
    key: str = "C"


@dataclass(slots=True)
class _TupletGroup:
    id: str
    anchors: list[_Anchor]
    start: int
    stop: int
    left: float
    right: float
    top: float
    count: int
    layer: int = 0
    y: float = 0.0


@dataclass(frozen=True, slots=True)
class SpanLayout:
    kind: str
    bbox: BBox
    source_ids: tuple[str, ...] = ()
    continuation: Literal["none", "start", "end"] = "none"
    allow_overlap: bool = False


@dataclass(frozen=True, slots=True)
class TextLayout:
    text: str
    bbox: BBox
    role: str
    lane_index: int
    font_size: float
    source_ids: tuple[str, ...] = ()
    verse: int = 1
    start: Fraction | None = None
    until: Fraction = Fraction()
    hyphen: bool = False
    duration: Fraction = Fraction()


@dataclass(slots=True)
class _OpenSlur:
    start: _Anchor
    obstacles: list[BBox] = field(default_factory=list)
    staccatos: list[_Anchor] = field(default_factory=list)


@dataclass(slots=True)
class _LaneSpanners:
    """单条声线的未闭合 spanner（tie/slur/slide）。"""

    tie: _Anchor | None = None
    slurs: list[_OpenSlur] = field(default_factory=list)
    slide: _Anchor | None = None
    trill: _Anchor | None = None


@dataclass(slots=True)
class _OpenSpanners:
    """每个声部一份；内部按声线（lane 序号）隔离，避免复调小节内跨声线串线。"""

    lanes: dict[LaneKey, _LaneSpanners] = field(default_factory=dict)
    continuations: set[tuple[LaneKey, str]] = field(default_factory=set)
    row_tops: dict[LaneKey, float] = field(default_factory=dict)

    def lane(self, index: LaneKey) -> _LaneSpanners:
        return self.lanes.setdefault(index, _LaneSpanners())
