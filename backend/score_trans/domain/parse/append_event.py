"""把待决记号附到事件上，按所属声线完成连线与滑音配对。"""

from __future__ import annotations

from fractions import Fraction

from ...models.score import (
    Event,
)
from ..performance_marks import (
    normalize_event_marks,
)
from ..pitch_spelling import jianpu_pitch_to_written
from .notation_types import (
    _contextual_syntax_error,
    _Token,
)
from .parse_events import (
    _set_slide_direction,
    _unique_marks,
    _validate_instrument_mark_target,
)
from .score_state import ScoreState


def append_event(
    state: ScoreState, event: Event, raw: str, token: _Token | None = None
) -> None:
    """把待决记号附到事件上，按所属声线完成连线与滑音配对。"""
    event.trill_start = event.trill_start or state.pending.trill_start
    event.trill_stop = event.trill_stop or state.pending.trill_stop
    if state.pending.trill_start:
        event.ornaments = _unique_marks(list(event.ornaments), ["trill-mark"])
    state.pending.trill_start = False
    state.pending.trill_stop = False
    state.pending.trill_token = None
    if state.pending.grace:
        if event.kind != "note":
            raise _contextual_syntax_error(
                state.pending.grace_token, "倚音标记后必须跟随音符，不能跟随休止符"
            )
        for position, target in (
            ("before", event.grace_before),
            ("after", event.grace_after),
        ):
            if position in state.pending.grace:
                if target:
                    raise _contextual_syntax_error(
                        state.pending.grace_token, "同一个音符的同侧倚音须合并为一组"
                    )
                target.extend(state.pending.grace[position])
    state.pending.grace.clear()
    state.pending.grace_token = None
    event.source_token = raw
    if token is not None:
        event.source_start_utf16 = token.start_utf16
        event.source_end_utf16 = token.end_utf16
    event.start = state.bar.cursor
    if state.pending.dynamic and event.dynamic is None:
        event.dynamic = state.pending.dynamic
        state.pending.dynamic = None
    event_articulations = list(
        event.articulations or ([event.articulation] if event.articulation else [])
    )
    event_ornaments = list(event.ornaments)
    event_technical = list(event.technical)
    if event.kind == "note":
        event_articulations = _unique_marks(
            event_articulations,
            state.bar.measure_articulations,
            state.pending.articulations,
        )
        event_ornaments = _unique_marks(
            event_ornaments, state.bar.measure_ornaments, state.pending.ornaments
        )
        event_technical = _unique_marks(event_technical, state.pending.technical)
    else:
        event_articulations = _unique_marks(
            event_articulations, state.pending.articulations
        )
        event_ornaments = _unique_marks(event_ornaments, state.pending.ornaments)
        event_technical = _unique_marks(event_technical, state.pending.technical)
    if event_articulations:
        event.articulations = event_articulations
        event.articulation = event_articulations[0]
    if event_ornaments:
        event.ornaments = event_ornaments
    if event_technical:
        event.technical = event_technical
    state.pending.articulations = []
    state.pending.ornaments = []
    state.pending.technical = []
    if state.pending.slide:
        event.slide_stop = True
        state.pending.slide = False
        state.pending.slide_token = None
    if event.slide_stop and event.kind != "note":
        raise _contextual_syntax_error(
            token, "连线滑音 ^lh 后必须跟随音符，不能跟休止符"
        )
    if (
        event.slide_stop
        and state.bar.lane in state.errors.playback_disconnected_lanes
        and state.bar.lane not in state.links.last_pitched_by_lane
    ):
        event.slide_stop = False
    if event.slide_stop:
        lane_last_pitched = state.links.last_pitched_by_lane.get(state.bar.lane)
        if lane_last_pitched is None:
            raise _contextual_syntax_error(token, "连线滑音 ^lh 前没有可连接的起始音")
        if state.recovery is not None:
            state.errors.slide_undo.append(
                (
                    lane_last_pitched,
                    lane_last_pitched.slide_start,
                    lane_last_pitched.slide_direction,
                )
            )
        lane_last_pitched.slide_start = True
        _set_slide_direction(
            lane_last_pitched,
            event,
            instrument_profile=state.options.instrument_profile,
            token=token,
        )
    if state.errors.connections_uncertain:
        if (
            event.slur_stop
            and not event.slur_start
            and not state.links.open_slur_by_lane.get(state.bar.lane)
        ):
            raise _contextual_syntax_error(
                token, "此前小节有语法错误，连音线的起点不可确定"
            )
        if (
            event.tie_stop
            and not event.tie_start
            and not state.links.open_tie_by_lane.get(state.bar.lane)
        ):
            raise _contextual_syntax_error(
                token, "此前小节有语法错误，延音线的起点不可确定"
            )
    if event.slur_start:
        state.links.open_slur_by_lane[state.bar.lane] = True
    if event.slur_stop and state.links.open_slur_by_lane.get(state.bar.lane):
        state.links.open_slur_by_lane[state.bar.lane] = False
    # Propagate tie across measures: if a previous note had tie_start,
    # the next note automatically receives tie_stop even without explicit ~
    # （按声线隔离：lane 1 末尾的 tie 只连到下一小节的 lane 1）
    if state.links.open_tie_by_lane.get(state.bar.lane) and not event.tie_stop:
        event.tie_stop = True
    if event.tie_start:
        state.links.open_tie_by_lane[state.bar.lane] = True
    elif event.tie_stop:
        state.links.open_tie_by_lane[state.bar.lane] = False
    for pitch in event.pitches:
        if pitch.accidental_text in {"n", "♮"}:
            _step, key_alter, _octave = jianpu_pitch_to_written(
                pitch.degree,
                Fraction(0, 1),
                pitch.octave,
                state.current_key,
            )
            pitch.accidental = -key_alter
    normalize_event_marks(event)
    _validate_instrument_mark_target(
        event, state.options.instrument_profile, token=token
    )
    if state.bar.measure_source_start_utf16 is None and token is not None:
        state.bar.measure_source_start_utf16 = token.start_utf16
        state.bar.measure_first_token = token
    state.repeat.repeat_applied_backward = False
    state.bar.events.append(event)
    state.bar.event_lanes.append(state.bar.lane)
    state.bar.events_in_current_lane += 1
    state.bar.cursor += event.duration
    if event.kind == "note":
        state.links.last_pitched_by_lane[state.bar.lane] = event
        state.errors.playback_disconnected_lanes.discard(state.bar.lane)
