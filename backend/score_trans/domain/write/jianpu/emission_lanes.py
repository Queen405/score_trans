"""将可见事件按声线分组，补齐起拍间隙并整理连线端点。"""

from __future__ import annotations

from .serializable_links import (
    _score_with_serializable_slurs,
    _drop_unpaired_tie_starts,
)
from collections.abc import Iterator
from dataclasses import dataclass
from fractions import Fraction

from ....models.common.types import PolyphonyMode
from ....models.score import DEFAULT_TEMPO, Event, JianpuScore, Measure
from ...notation.measure_meter import effective_meter
from ...notation.render_notation import _merge_measure
from ...score.voices import (
    measure_is_polyphonic,
    measure_lanes,
)
from .event_tokens import _full_measure_rest


def serializable_score(score: JianpuScore) -> JianpuScore:
    adjusted = _score_with_serializable_slurs(score)
    _drop_unpaired_tie_starts(adjusted)
    return adjusted


def _fill_lane_gaps(span: Fraction, events: list[Event]) -> list[Event]:
    """为声线补间/补尾休止符，至少覆盖指定时长。

    声线内事件按 (start, 原序) 排列；``<forward>`` 或 hidden/generated
    事件留下的空隙以普通休止符填补，保证 ``&`` 分隔的各声线时间对齐。
    """
    filled: list[Event] = []
    cursor = Fraction(0, 1)
    for event in events:
        start = event.start if event.start is not None else cursor
        if start > cursor:
            filled.append(Event(kind="rest", duration=start - cursor))
        filled.append(event)
        end = start + event.duration
        if end > cursor:
            cursor = end
    tail = span - cursor
    if tail > 0:
        filled.append(Event(kind="rest", duration=tail))
    return filled


def _measure_emission_lanes(
    measure: Measure, polyphony_mode: PolyphonyMode
) -> list[list[Event]] | None:
    """返回按声线拆分的事件列表（含补全休止符）；无需拆分时返回 None。

    - flatten：先合并可共享时值与记号的同步音，无法安全合并时仍保留声线。
    - auto：仅当不同 voice 在同一 staff 上时间重叠（真复调）才拆分；
      OMR 伪拆的顺序 voice 仍合并为单线。
    """
    if polyphony_mode == "flatten":
        measure = _merge_measure(measure)
    lanes = measure_lanes(measure)
    if len(lanes) < 2:
        return None
    if not measure_is_polyphonic(measure):
        return None
    return [_fill_lane_gaps(measure.duration, events) for _key, events in lanes]


def _single_lane_events(source: list[Event]) -> list[Event]:
    """交替声线共享时间轴，隐藏休止只补未被其他声线占用的时间。"""
    if all(event.start is not None for event in source):
        source = sorted(source, key=lambda event: event.start or Fraction(0))
    visible: list[Event] = []
    hidden_end = Fraction(0)
    for event in source:
        if event.kind == "rest" and event.hidden and event.tuplet_id is None:
            # 无定位的删除占位符和隐藏整小节不产生可见休止符。
            if event.start is not None and not event.measure_rest:
                hidden_end = max(hidden_end, event.start + event.duration)
        else:
            visible.append(event)
    if not visible:
        return []
    return _fill_lane_gaps(hidden_end, visible)


def _measure_event_groups(
    measures: list[Measure],
    index: int,
    polyphony_mode: PolyphonyMode,
    *,
    has_leading_declaration: bool,
) -> list[list[Event]]:
    measure = measures[index]
    if polyphony_mode == "flatten":
        measure = _merge_measure(measure)
    lanes = _measure_emission_lanes(measure, polyphony_mode)
    if lanes is not None:
        return lanes
    events = _single_lane_events(measure.events)
    if events:
        return [events]

    follows_bare_repeat_end = _after_repeat(measures, index, has_leading_declaration)
    ends_at_next_repeat_start = _before_repeat(measures, index)
    if (
        measure.repeat_end
        or measure.repeat_count > 1
        or follows_bare_repeat_end
        or ends_at_next_repeat_start
    ):
        # These repeat boundaries can consume a bare barline or attach to the previous measure.
        _empty_repeat(events, measure)
    return [events]


@dataclass(frozen=True, slots=True)
class WrittenMeasure:
    index: int
    measure: Measure
    lead_tokens: list[str]
    tempo_line: str | None
    prefix: str

    @property
    def body_offset(self) -> int:
        return len(self.prefix) + (
            len(" ".join(self.lead_tokens)) + 1 if self.lead_tokens else 0
        )


def written_measures(score: JianpuScore) -> Iterator[WrittenMeasure]:
    """正文和来源区间共用同一组小节声明。多小节休止只输出一行。"""
    if not score.measures:
        return
    first = score.measures[0]
    current_key = first.target_key
    current_beats, current_beat_type = effective_meter(first)
    current_tempo = score.tempo or DEFAULT_TEMPO
    index = 0
    while index < len(score.measures):
        measure = score.measures[index]
        tempo_line, current_tempo = _tempo_change(measure, score, index, current_tempo)
        lead_tokens: list[str] = []
        if measure.target_key != current_key:
            lead_tokens.append(f"1={measure.target_key}")
            current_key = measure.target_key
        measure_beats, measure_beat_type = effective_meter(measure)
        if (measure_beats, measure_beat_type) != (current_beats, current_beat_type):
            lead_tokens.append(f"{measure_beats}/{measure_beat_type}")
            current_beats, current_beat_type = measure_beats, measure_beat_type

        prefix = "|: " if index == 0 and measure.repeat_start else ""
        yield WrittenMeasure(index, measure, lead_tokens, tempo_line, prefix)
        index += measure.multi_rest_count


def _after_repeat(
    measures: list[Measure], index: int, has_leading_declaration: bool
) -> bool:
    measure = measures[index]
    previous = measures[index - 1] if index > 0 else None
    follows_bare_repeat_end = (
        previous is not None
        and previous.repeat_end
        and not previous.section_end
        and not measure.repeat_start
        and not has_leading_declaration
    )
    return follows_bare_repeat_end


def _before_repeat(measures: list[Measure], index: int) -> bool:
    measure = measures[index]
    ends_at_next_repeat_start = (
        index + 1 < len(measures)
        and measures[index + 1].repeat_start
        and not measure.section_end
        and measure.ending_stop is None
        and measure.ending_discontinue is None
    )
    return ends_at_next_repeat_start


def _empty_repeat(events: list[Event], measure: Measure) -> None:
    full_rest = next(
        (
            event
            for event in measure.events
            if event.hidden and _full_measure_rest([event], measure) is event
        ),
        None,
    )
    events.append(
        full_rest
        or Event(kind="rest", duration=measure.duration, hidden=True, measure_rest=True)
    )


def _tempo_change(
    measure: Measure, score: JianpuScore, index: int, current_tempo: int
) -> tuple[str | None, int]:
    tempo_in_header = index == 0 and score.tempo == measure.tempo
    tempo_line: str | None = None
    if measure.tempo is not None and (
        measure.tempo != current_tempo
        or (measure.tempo_declared and not tempo_in_header)
    ):
        tempo_line = f"tempo={measure.tempo}"
        current_tempo = measure.tempo
    return tempo_line, current_tempo
