from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction
from typing import Literal

from .common.types import InstrumentProfile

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


TextRole = Literal[
    "title", "instrument", "lyric", "expression", "footer", "measure_number", "other"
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
    slur_start: bool = False
    slur_stop: bool = False
    slide_start: bool = False
    slide_stop: bool = False
    slide_direction: SlideDirection | None = None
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


@dataclass(slots=True, init=False)
class Measure:
    source_number: str
    display_measure_number: str | int
    duration: Fraction
    beats: list[Beat] = field(default_factory=list)
    events: list[Event] = field(default_factory=list)
    text_blocks: list[TextBlock] = field(default_factory=list)
    validation_errors: list[str] = field(default_factory=list)
    beats_per_measure: int = 4
    beat_type: int = 4
    tempo: int | None = None
    tempo_declared: bool = False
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

    def __init__(
        self,
        source_number: str,
        display_measure_number: str | int | None = None,
        duration: Fraction = Fraction(0, 1),
        beats: list[Beat] | None = None,
        events: list[Event] | None = None,
        text_blocks: list[TextBlock] | None = None,
        validation_errors: list[str] | None = None,
        beats_per_measure: int = 4,
        beat_type: int = 4,
        tempo: int | None = None,
        source_key: str = "C",
        target_key: str = "C",
        repeat_start: bool = False,
        repeat_end: bool = False,
        display_number: str | int | None = None,
        repeat_count: int = 1,
        ending_start: str | None = None,
        ending_resume: str | None = None,
        ending_stop: str | None = None,
        ending_discontinue: str | None = None,
        section_end: bool = False,
        new_page: bool = False,
        new_system: bool = False,
        source_page_index: int | None = None,
        source_start_utf16: int | None = None,
        source_end_utf16: int | None = None,
        syntax_error: str | None = None,
        tempo_declared: bool = False,
        multi_rest_count: int = 1,
    ) -> None:
        if display_measure_number is None:
            display_measure_number = (
                display_number if display_number is not None else source_number
            )
        self.source_number = source_number
        self.display_measure_number = display_measure_number
        self.duration = duration
        self.beats = beats if beats is not None else []
        self.events = events if events is not None else []
        self.text_blocks = text_blocks if text_blocks is not None else []
        self.validation_errors = (
            validation_errors if validation_errors is not None else []
        )
        self.beats_per_measure = beats_per_measure
        self.beat_type = beat_type
        self.tempo = tempo
        self.tempo_declared = tempo_declared
        self.source_key = source_key
        self.target_key = target_key
        self.repeat_start = repeat_start
        self.repeat_end = repeat_end
        self.repeat_count = repeat_count
        self.multi_rest_count = multi_rest_count
        self.ending_start = ending_start
        self.ending_resume = ending_resume
        self.ending_stop = ending_stop
        self.ending_discontinue = ending_discontinue
        self.section_end = section_end
        self.new_page = new_page
        self.new_system = new_system
        self.source_page_index = source_page_index
        self.source_start_utf16 = source_start_utf16
        self.source_end_utf16 = source_end_utf16
        self.syntax_error = syntax_error

    @property
    def display_number(self) -> str | int:
        return self.display_measure_number

    @display_number.setter
    def display_number(self, value: str | int) -> None:
        self.display_measure_number = value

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
    musicxml_part_id: str | None = None
    clef_sign: str | None = None
    clef_line: int | None = None
    clefs_by_staff: dict[str, tuple[str, int | None]] = field(default_factory=dict)
    page_index: int = 0
    page_count: int = 1
    page_input_file_name: str = ""

    @property
    def beat_duration(self) -> Fraction:
        return Fraction(4, self.beat_type)


JianpuEvent = Event
JianpuBeat = Beat
JianpuMeasure = Measure
OCRTextBlock = TextBlock
