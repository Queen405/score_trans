from __future__ import annotations

from dataclasses import KW_ONLY, dataclass, field
from fractions import Fraction
from typing import Literal

from .common.types import (
    AccidentalMode,
    InstrumentProfile,
    PolyphonyMode,
    TargetKeyOrAuto,
)

DEFAULT_TEMPO = 120


@dataclass(slots=True)
class DocumentState:
    """Latest notation state shared by text and per-page MusicXML parsing."""

    key: str = "C"
    beats: int = 4
    beat_type: int = 4
    tempo: int = DEFAULT_TEMPO
    tempo_explicit: bool = False
    # MusicXML duration units per quarter note; omitted attributes inherit it.
    divisions: int = 1
    divisions_by_part: dict[str, int] = field(default_factory=dict)
    # Per-part notation state for cross-page continuation of multi-part scores.
    part_states: dict[str, "DocumentState"] = field(default_factory=dict)


TextRole = Literal[
    "title",
    "instrument",
    "lyric",
    "expression",
    "footer",
    "measure_number",
    "chord",
    "other",
]
# "extension" 仅为渲染层瞬态事件：长音符按拍位拆分后，第 2..n 个槽位的短横线。
EventKind = Literal["note", "rest", "extension"]
SlideDirection = Literal["up", "down"]
GracePosition = Literal["before", "after"]
BeamStatus = Literal[
    "begin",
    "continue",
    "end",
    "forward-hook",
    "backward-hook",
]


@dataclass(slots=True)
class TextBlock:
    text: str
    bbox: tuple[float, float, float, float] | None = None
    confidence: float | None = None
    role: TextRole = "other"
    font_size: float | None = None
    measure_number: str | int | None = None
    start: Fraction | None = None
    placement: str | None = None
    staff: str | None = None
    direction_kind: str | None = None
    direction_attributes: dict[str, str] = field(default_factory=dict)
    direction_sources: list[str] = field(default_factory=list)
    direction_lane: int = 1
    direction_voice: str | None = None
    mark_offset: int | None = None
    lyric_verse: int | None = None
    duration: Fraction | None = None


@dataclass(slots=True)
class JianpuPitch:
    degree: int
    octave: int = 0
    accidental: Fraction = Fraction(0, 1)
    midi: Fraction | None = None
    step: str | None = None
    alter: Fraction = Fraction(0, 1)
    accidental_text: str | None = None
    source_id: str | None = None
    accidental_source_id: str | None = None
    tie_start: bool = field(default=False, kw_only=True, compare=False)
    tie_stop: bool = field(default=False, kw_only=True, compare=False)
    grace_span_utf16: tuple[int, int] | None = field(
        default=None, kw_only=True, compare=False, repr=False
    )
    token_index: int = field(default=0, compare=False, repr=False)

    def __post_init__(self) -> None:
        self.accidental = Fraction(self.accidental)
        self.alter = Fraction(self.alter)
        if self.midi is not None:
            self.midi = Fraction(self.midi)

    @property
    def rank(self) -> float:
        return self.octave * 10 + self.degree + float(self.accidental) * 0.1


@dataclass(slots=True)
class TupletSpan:
    id: str
    number: str = "1"
    start: bool = False
    stop: bool = False


@dataclass(slots=True)
class Beam:
    number: str
    status: BeamStatus


@dataclass(slots=True)
class Event:
    kind: EventKind
    duration: Fraction
    pitches: list[JianpuPitch] = field(default_factory=list)
    dotted: int = 0
    tie_start: bool = False
    tie_stop: bool = False
    slur_open_id: str | None = field(default=None, kw_only=True)
    slur_close_id: str | None = field(default=None, kw_only=True)
    slur_start: bool = False
    slur_stop: bool = False
    slide_start: bool = False
    slide_stop: bool = False
    slide_direction: SlideDirection | None = None
    sweep_step: int = field(default=0, kw_only=True)
    sweep_sources: tuple[str, ...] = field(default=(), kw_only=True)
    guzheng_slides: bool = field(default=False, kw_only=True)
    lyric: str | None = None
    lyrics: dict[int, str] = field(default_factory=dict)
    dynamic: str | None = None
    articulation: str | None = None
    articulations: list[str] = field(default_factory=list)
    ornaments: list[str] = field(default_factory=list)
    technical: list[str] = field(default_factory=list)
    # Grace pitches are independent of the principal note and never advance
    # its metric cursor. Multiple pitches form a sequential sixteenth-note run.
    grace_before: list[JianpuPitch] = field(default_factory=list)
    grace_after: list[JianpuPitch] = field(default_factory=list)
    trill_start: bool = False
    trill_stop: bool = False
    voice: str | None = None
    staff: str | None = None
    start: Fraction | None = None
    generated: bool = False
    display_octaves: int = 0
    source_token: str | None = None
    tuplet_id: str | None = None
    tuplet_count: int | None = None
    tuplet_normal_count: int | None = None
    tuplet_index: int | None = None
    tuplet_start: bool = False
    tuplet_stop: bool = False
    tuplet_spans: list[TupletSpan] = field(default_factory=list)
    beams: list[Beam] = field(default_factory=list)
    source_ids: list[str] = field(default_factory=list)
    source_roles: dict[str, list[str]] = field(default_factory=dict)
    # Index into each role's ID list, keyed by mark ID, pitch token or dot position.
    source_slots: dict[str, int] = field(
        default_factory=dict, compare=False, repr=False
    )
    prefix_offsets: list[int] = field(default_factory=list, compare=False, repr=False)
    member_offset: int = field(default=0, compare=False, repr=False)
    source_start_utf16: int | None = None
    source_end_utf16: int | None = None
    measure_rest: bool = False
    # 由删除产生的休止符：MusicXML 用 print-object="no" 标记，解析时置 True；
    # 简谱文本与 SVG 渲染都会跳过它（那一拍从输出中消失，节奏由 MusicXML 保留）。
    hidden: bool = False

    @property
    def is_chord(self) -> bool:
        return len(self.pitches) > 1


@dataclass(slots=True)
class Beat:
    index: int
    duration: Fraction
    start: Fraction = Fraction(0, 1)
    events: list[Event] = field(default_factory=list)


@dataclass(slots=True)
class RangeSegment:
    sign: str
    start: Fraction
    end: Fraction
    progress: Fraction
    finish: Fraction
    above: bool
    lane: int
    source_ids: list[str] = field(default_factory=list)
    voice: str | None = None
    end_source_ids: list[str] = field(default_factory=list)


@dataclass(slots=True)
class Measure:
    source_number: str
    _: KW_ONLY
    display_number: str | int | None = None
    duration: Fraction = Fraction(0, 1)
    beats: list[Beat] = field(default_factory=list)
    events: list[Event] = field(default_factory=list)
    text_blocks: list[TextBlock] = field(default_factory=list)
    ranges: list[RangeSegment] = field(default_factory=list)
    validation_errors: list[str] = field(default_factory=list)
    beats_per_measure: int = 4
    beat_type: int = 4
    tempo: int | None = None
    tempo_declared: bool = False
    # 固定调与原调相同时也要保留选择，供小节改调后重记。
    display_key: TargetKeyOrAuto = "auto"
    display_accidentals: AccidentalMode = "auto"
    display_voices: PolyphonyMode = "auto"
    source_key: str = "C"
    target_key: str = "C"
    repeat_start: bool = False
    repeat_end: bool = False
    repeat_count: int = 1
    multi_rest_count: int = 1
    ending_start: str | None = None
    ending_resume: str | None = None
    ending_stop: str | None = None
    ending_discontinue: str | None = None
    section_end: bool = False
    new_page: bool = False
    new_system: bool = False
    source_page_index: int | None = None
    source_start_utf16: int | None = None
    source_end_utf16: int | None = None
    # 容错渲染：该小节源码有语法错误，需要在小节上标出。整小节无法解析时
    # 内容被丢弃，只保留占位；严格解析路径始终为 None。
    syntax_error: str | None = None
    # 跨页补出的静默小节不属于任何可编辑源码。
    absent_part: bool = False
    # MusicXML 弱起或首尾不完全小节按实际跨度计时。
    implicit: bool = False

    def __post_init__(self) -> None:
        # 版面可以重编号，原始小节号仍用于定位 MusicXML。
        if self.display_number is None:
            self.display_number = self.source_number

    @property
    def span_duration(self) -> Fraction:
        ends = (
            (event.start or Fraction(0, 1)) + event.duration for event in self.events
        )
        return max(ends, default=Fraction(0, 1))


@dataclass(slots=True)
class JianpuScore:
    title: str | None = None
    target_key: str = "C"
    source_key: str = "C"
    beats: int = 4
    beat_type: int = 4
    tempo: int | None = None
    instrument_profile: InstrumentProfile = "general"
    measures: list[Measure] = field(default_factory=list)
    text_blocks: list[TextBlock] = field(default_factory=list)
    validation_errors: list[str] = field(default_factory=list)
    part_index: int = 0
    part_name: str = ""
    part_count: int = 1
    part_staff: str | None = None
    part_group: int | None = None
    musicxml_part_id: str | None = None
    clef_sign: str | None = None
    clef_line: int | None = None
    clefs_by_staff: dict[str, tuple[str, int | None]] = field(default_factory=dict)
    page_index: int = 0
    page_count: int = 1
    page_input_file_name: str = ""
    # 首个有效分谱携带整份文档的源页名，空页没有独立的分谱对象。
    source_page_names: tuple[str, ...] = ()
    notation_text: str = field(default="", compare=False, repr=False)

    @property
    def beat_duration(self) -> Fraction:
        return Fraction(4, self.beat_type)


JianpuEvent = Event
JianpuBeat = Beat
JianpuMeasure = Measure
OCRTextBlock = TextBlock
