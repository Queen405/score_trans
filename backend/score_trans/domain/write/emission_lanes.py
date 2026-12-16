"""将可见事件按声线分组，补齐起拍间隙并整理连线端点。"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from copy import deepcopy
from dataclasses import dataclass
from fractions import Fraction

from ...models.common.types import PolyphonyMode
from ...models.score import DEFAULT_TEMPO, Event, JianpuScore, Measure
from ...utils.warnings import localized_warning
from ..constants import DYNAMICS
from ..voices import (
    LaneKey,
    lane_key,
    measure_is_polyphonic,
    measure_lanes,
)
from .event_tokens import _full_measure_rest

logger = logging.getLogger(__name__)


def serializable_score(score: JianpuScore) -> JianpuScore:
    adjusted = _score_with_serializable_slurs(score)
    _drop_unpaired_tie_starts(adjusted)
    if score.musicxml_part_id:
        for raw, written in zip(score.measures, adjusted.measures, strict=True):
            _record_unwritten_marks(raw, written)
    return adjusted


def _record_unwritten_marks(raw: Measure, written: Measure) -> None:
    """不让孤立的延音线自动吞掉下一次起奏，保留原声线及四分音符偏移。"""
    for src, dst in zip(
        _events_grouped_by_voice(raw.events), written.events, strict=True
    ):
        for key in ("tie_start", "tie_stop", "slur_start", "slur_stop", "dynamic"):
            value = getattr(src, key)
            if value and value != getattr(dst, key):
                mark = key if value is True else f"{key}={value}"
                voice = " ".join((src.voice or "1").split())
                written.transcription_notes.append(f"{mark} v{voice} @{src.start or 0}")


def _score_with_serializable_slurs(score: JianpuScore) -> JianpuScore:
    adjusted = deepcopy(score)
    pending: dict[LaneKey, Event] = {}
    dropped_starts = dropped_stops = 0
    for measure in adjusted.measures:
        if measure.span_duration > measure.duration:
            dropped_starts += len(pending)
            pending.clear()
        measure.events = _events_grouped_by_voice(measure.events)
        for event in measure.events:
            current_lane = lane_key(event)
            if event.kind == "note" and not event.pitches:
                localized_warning(
                    logger,
                    "warning.pitch",
                    "小节 %s 含无音高 note，简谱文本按休止符输出",
                    measure=measure.source_number,
                )
                event.kind = "rest"
            if event.dynamic and event.dynamic not in DYNAMICS:
                localized_warning(
                    logger,
                    "warning.dynamic",
                    "小节 %s 含不支持的力度 %s，简谱文本已忽略",
                    measure=measure.source_number,
                    value=event.dynamic,
                )
                event.dynamic = None
            if event.kind == "rest" and event.hidden:
                continue
            if event.kind == "rest":
                event.lyric = None
                event.lyrics.clear()
            source_start = event.slur_start
            source_stop = event.slur_stop
            event.slur_start = False
            event.slur_stop = False

            if source_stop:
                opening = _matching_slur(pending, current_lane, event)
                if opening is None:
                    dropped_stops += 1
                else:
                    opening.slur_start = True
                    event.slur_stop = True
            if source_start:
                if current_lane in pending or event.slur_stop:
                    dropped_starts += 1
                else:
                    pending[current_lane] = event
        if measure.span_duration > measure.duration:
            dropped_starts += len(pending)
            pending.clear()
    dropped_starts += len(pending)
    if dropped_starts or dropped_stops:
        localized_warning(
            logger,
            "warning.slurs",
            "简谱文本仅支持非嵌套连音线，已忽略 %d 个起点和 %d 个终点",
            starts=dropped_starts,
            ends=dropped_stops,
        )
    return adjusted


def _drop_unpaired_tie_starts(score: JianpuScore) -> None:
    """简谱的 ~ 会自动连接下一音。原谱未明确续接时保留下一音的重新起奏。"""
    pending: dict[LaneKey, Event] = {}
    invalid_previous = False
    for measure in score.measures:
        if invalid_previous:
            for event in measure.events:
                if not event.start:
                    event.tie_stop = False
        invalid_previous = (
            measure.span_duration > measure.duration and measure_is_polyphonic(measure)
        )
        for event in measure.events:
            key = lane_key(event)
            previous = pending.pop(key, None)
            if previous and not event.tie_stop:
                previous.tie_start = False
            if event.tie_start:
                pending[key] = event


def _events_grouped_by_voice(events: list[Event]) -> list[Event]:
    def key(
        item: tuple[int, Event],
    ) -> tuple[tuple[int, int | str], tuple[int, int | str], Fraction, int]:
        index, event = item
        voice = (event.voice or "1").strip()
        voice_key: tuple[int, int | str] = (
            (0, int(voice)) if voice.isdigit() else (1, voice)
        )
        staff = (event.staff or "").strip()
        staff_key: tuple[int, int | str] = (
            (0, int(staff)) if staff.isdigit() else (1, staff)
        )
        return (voice_key, staff_key, event.start or Fraction(0, 1), index)

    return [event for _index, event in sorted(enumerate(events), key=key)]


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

    - flatten：一律不拆分（旧拍平行为）。
    - auto：仅当不同 voice 在同一 staff 上时间重叠（真复调）才拆分；
      OMR 伪拆的顺序 voice 仍合并为单线。
    """
    if polyphony_mode == "flatten":
        return None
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
    return _fill_lane_gaps(hidden_end, visible)


def _measure_event_groups(
    measures: list[Measure],
    index: int,
    polyphony_mode: PolyphonyMode,
    *,
    has_leading_declaration: bool,
) -> list[list[Event]]:
    measure = measures[index]
    lanes = _measure_emission_lanes(measure, polyphony_mode)
    if lanes is not None:
        return lanes
    if polyphony_mode == "flatten" and measure_is_polyphonic(measure):
        return [measure.events]

    events = _single_lane_events(measure.events)
    if events:
        return [events]

    previous = measures[index - 1] if index > 0 else None
    follows_bare_repeat_end = (
        previous is not None
        and previous.repeat_end
        and not previous.section_end
        and not measure.repeat_start
        and not has_leading_declaration
    )
    ends_at_next_repeat_start = (
        index + 1 < len(measures)
        and measures[index + 1].repeat_start
        and not measure.section_end
        and measure.ending_stop is None
        and measure.ending_discontinue is None
    )
    if (
        measure.repeat_end
        or measure.repeat_count > 1
        or follows_bare_repeat_end
        or ends_at_next_repeat_start
    ):
        # These repeat boundaries can consume a bare barline or attach to the previous measure.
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
            or Event(
                kind="rest", duration=measure.duration, hidden=True, measure_rest=True
            )
        )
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
    current_beats = first.beats_per_measure
    current_beat_type = first.beat_type
    current_tempo = score.tempo or DEFAULT_TEMPO
    index = 0
    while index < len(score.measures):
        measure = score.measures[index]
        tempo_in_header = index == 0 and score.tempo == measure.tempo
        lead_tokens: list[str] = []
        tempo_line: str | None = None
        if measure.tempo is not None and (
            measure.tempo != current_tempo
            or (measure.tempo_declared and not tempo_in_header)
        ):
            tempo_line = f"tempo={measure.tempo}"
            current_tempo = measure.tempo
        if measure.target_key != current_key:
            lead_tokens.append(f"1={measure.target_key}")
            current_key = measure.target_key
        if (
            measure.beats_per_measure != current_beats
            or measure.beat_type != current_beat_type
        ):
            lead_tokens.append(f"{measure.beats_per_measure}/{measure.beat_type}")
            current_beats = measure.beats_per_measure
            current_beat_type = measure.beat_type

        prefix = "|: " if index == 0 and measure.repeat_start else ""
        yield WrittenMeasure(index, measure, lead_tokens, tempo_line, prefix)
        index += measure.multi_rest_count


def _matching_slur(
    pending: dict[LaneKey, Event], lane: LaneKey, end: Event
) -> Event | None:
    if lane in pending and pending[lane].slur_open_id == end.slur_close_id:
        return pending.pop(lane)
    matches = [
        key
        for key, event in pending.items()
        if key[0] == lane[0] and event.slur_open_id == end.slur_close_id
    ]
    if len(matches) == 1:
        return pending.pop(matches[0])
    if not matches and len(pending) == 1 and lane in pending:
        return pending.pop(lane)
    return None
