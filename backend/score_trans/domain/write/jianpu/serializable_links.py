from __future__ import annotations
import logging
from copy import deepcopy
from fractions import Fraction
from ....models.score import Event, JianpuScore, Measure
from ....utils.warnings import localized_warning
from ...notation.constants import DYNAMICS
from ...score.voices import (
    LaneKey,
    lane_key,
    measure_is_polyphonic,
)


logger = logging.getLogger(__name__)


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
            _normalize_event(measure, event)
            if event.kind == "rest" and event.hidden:
                continue
            if event.kind == "rest":
                event.lyric = None
                event.lyrics.clear()
            starts, stops = _match_links(event, pending, current_lane)
            dropped_starts += starts
            dropped_stops += stops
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
            _clear_initial_ties(measure)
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


def _normalize_event(measure: Measure, event: Event) -> None:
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


def _match_links(
    event: Event, pending: dict[LaneKey, Event], current_lane: LaneKey
) -> tuple[int, int]:
    dropped_starts = dropped_stops = 0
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
    return dropped_starts, dropped_stops


def _clear_initial_ties(measure: Measure) -> None:
    for event in measure.events:
        if not event.start:
            event.tie_stop = False
