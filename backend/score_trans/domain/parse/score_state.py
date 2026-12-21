"""分开记录小节、待决记号、反复、声线连线与容错状态。各分谱独立创建。"""

from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction
from typing import TYPE_CHECKING

from ...models.score import (
    Event,
    GracePosition,
    JianpuPitch,
    JianpuScore,
    SlideDirection,
    TextBlock,
)
from .notation_types import (
    JianpuOptions,
    _Token,
)

if TYPE_CHECKING:
    from .measures.recovery import _PreviewRecovery


@dataclass(slots=True)
class PendingMarks:
    """只挂到下一个事件的力度、演奏法、倚音及滑音。"""

    dynamic: str | None = None
    dynamic_offset: int | None = None
    mark_offsets: list[int] = field(default_factory=list)
    articulations: list[str] = field(default_factory=list)
    ornaments: list[str] = field(default_factory=list)
    technical: list[str] = field(default_factory=list)
    grace: dict[GracePosition, list[JianpuPitch]] = field(default_factory=dict)
    grace_token: _Token | None = None
    trill_start: bool = False
    trill_stop: bool = False
    trill_token: _Token | None = None
    slide: bool = False
    slide_token: _Token | None = None


@dataclass(slots=True)
class MeasureDraft:
    """本小节内累计的事件、声线位置和源码范围。切换声线时游标回到零。"""

    events: list[Event] = field(default_factory=list)
    blocks: list[TextBlock] = field(default_factory=list)
    cursor: Fraction = Fraction(0, 1)
    measure_articulations: list[str] = field(default_factory=list)
    measure_ornaments: list[str] = field(default_factory=list)
    measure_number: int = 1
    measure_source_start_utf16: int | None = None
    lane: int = 1
    event_lanes: list[int] = field(default_factory=list)
    events_in_current_lane: int = 0
    measure_first_token: _Token | None = None
    lane_separator_tokens: dict[int, _Token] = field(default_factory=dict)


@dataclass(slots=True)
class RepeatState:
    """跨小节的反复与房子。空小节被吞并时不能提前消费起始标记。"""

    repeat_count: int = 1
    repeat_applied_backward: bool = False
    next_repeat_start: bool = False
    ending_start: str | None = None
    ending_token: _Token | None = None
    open_ending: str | None = None
    used_ending_numbers: set[str] = field(default_factory=set)
    auto_closed_ending_index: int | None = None
    nested_repeat_token: _Token | None = None
    skip_empty_bar_after_repeat_end: bool = False
    last_multi_rest_end: int = 0


@dataclass(slots=True)
class LaneConnections:
    """按声线分别记录跨小节连线。声线 1 的末音不能接到声线 2 的首音。"""

    open_slur_by_lane: dict[int, bool] = field(default_factory=dict)
    open_tie_by_lane: dict[int, bool] = field(default_factory=dict)
    last_pitched_by_lane: dict[int, Event] = field(default_factory=dict)


@dataclass(slots=True)
class RecoveryState:
    """恢复时暂存已丢弃的时值与可撤销的滑音，避免错误传播到正常小节。"""

    discarding: bool = False
    discarded_duration: Fraction | None = None
    playback_disconnected_lanes: set[int] = field(default_factory=set)
    connections_uncertain: bool = False
    slide_undo: list[tuple[Event, bool, SlideDirection | None]] = field(
        default_factory=list
    )


@dataclass(slots=True)
class ScoreState:
    """一份分谱独享。跨页只传 DocumentState 中的调、拍和速度，不共享未完成小节。"""

    options: JianpuOptions
    score: JianpuScore
    recovery: _PreviewRecovery | None
    current_key: str
    current_beats: int
    current_beat_type: int
    current_tempo: int
    tempo_explicit: bool
    pending: PendingMarks = field(default_factory=PendingMarks)
    bar: MeasureDraft = field(default_factory=MeasureDraft)
    repeat: RepeatState = field(default_factory=RepeatState)
    links: LaneConnections = field(default_factory=LaneConnections)
    errors: RecoveryState = field(default_factory=RecoveryState)


def remember_measure_token(state: ScoreState, token: _Token) -> None:
    """记录本小节的起始源码位置。"""
    if state.bar.measure_source_start_utf16 is None:
        state.bar.measure_source_start_utf16 = token.start_utf16
        state.bar.measure_first_token = token
