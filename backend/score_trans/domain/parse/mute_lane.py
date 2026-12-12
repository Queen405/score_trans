"""试听容错只替换错误声线，保留其他声线及其起拍。"""

from __future__ import annotations

from fractions import Fraction

from ...models.score import (
    Event,
)
from .score_state import ScoreState


def mute_playback_lane(
    state: ScoreState, lane: int, *, known_duration: bool = False
) -> None:
    """局部试听遇错时只静音当前声线，其他声线继续按原起拍播放。"""
    assert state.recovery is not None
    state.recovery.muted_lanes.setdefault(len(state.score.measures), set()).add(lane)
    # Before flush_measure, w0 still carries its lexical duration (four
    # quarters), which may not match the current meter.
    if any(
        event.measure_rest and number == lane
        for event, number in zip(state.bar.events, state.bar.event_lanes, strict=True)
    ):
        known_duration = False
    kept = [
        (event, number)
        for event, number in zip(state.bar.events, state.bar.event_lanes, strict=True)
        if number != lane
    ]
    state.bar.events = [event for event, _ in kept]
    state.bar.event_lanes = [number for _, number in kept]
    duration = Fraction(state.current_beats * 4, state.current_beat_type)
    if known_duration:
        duration = max(duration, state.bar.cursor)
    rest = Event(
        kind="rest",
        duration=duration,
        start=Fraction(0),
        generated=True,
        hidden=True,
        measure_rest=not known_duration,
    )
    state.bar.events.append(rest)
    state.bar.event_lanes.append(lane)
    state.links.open_slur_by_lane.pop(lane, None)
    state.links.open_tie_by_lane.pop(lane, None)
    state.links.last_pitched_by_lane.pop(lane, None)
    state.errors.playback_disconnected_lanes.add(lane)
    if lane == state.bar.lane:
        state.bar.cursor = rest.duration
        state.bar.events_in_current_lane = 1
        state.pending.dynamic = None
        state.pending.articulations.clear()
        state.pending.ornaments.clear()
        state.pending.technical.clear()
        state.pending.grace.clear()
        state.pending.grace_token = None
        state.pending.trill_start = state.pending.trill_stop = False
        state.pending.trill_token = None
        state.pending.slide = False
        state.pending.slide_token = None


def finish_playback_lane(state: ScoreState) -> None:
    """当可确定的声线时值超过拍号时，静音区间也须延长。"""
    # The fallback rest already occupies the meter. Preserve a longer span
    # only when every rhythmic token in the discarded lane was determinate.
    if state.errors.discarded_duration is None:
        return
    target = Fraction(state.current_beats * 4, state.current_beat_type)
    if state.errors.discarded_duration > target:
        rest = state.bar.events[-1]
        rest.measure_rest = False
        rest.duration = state.errors.discarded_duration
