"""把待决记号附到事件上，按所属声线完成连线与滑音配对。"""

from __future__ import annotations

from fractions import Fraction

from ....models.common.messages import msg
from ....models.score import Event
from ...notation.performance_marks import normalize_event_marks
from ...notation.pitch_spelling import jianpu_pitch_to_written
from ..notation_types import (
    _contextual_syntax_error,
    _Token,
)
from ..syntax.parse_events import (
    _set_slide_direction,
    _unique_marks,
    _validate_instrument_mark_target,
)
from ..score_state import ScoreState, remember_measure_token


def _attach_grace_and_trill(state: ScoreState, event: Event) -> None:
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
                state.pending.grace_token, msg("diagnostic.graceRest")
            )
        _attach_grace(state, event)
    state.pending.grace.clear()
    state.pending.grace_token = None


def _attach_prefixes(state: ScoreState, event: Event) -> None:
    event.prefix_offsets = state.pending.mark_offsets
    state.pending.mark_offsets = []
    if state.pending.dynamic and event.dynamic is None:
        event.dynamic = state.pending.dynamic
        if state.pending.dynamic_offset is not None:
            event.prefix_offsets.append(state.pending.dynamic_offset)
        state.pending.dynamic = None
        state.pending.dynamic_offset = None


def _apply_marks(state: ScoreState, event: Event) -> None:
    _attach_prefixes(state, event)
    event_articulations = list(
        event.articulations or ([event.articulation] if event.articulation else [])
    )
    event_ornaments = list(event.ornaments)

    note = event.kind == "note"
    event_articulations = _unique_marks(
        event_articulations,
        state.bar.measure_articulations if note else [],
        state.pending.articulations,
    )
    event_ornaments = _unique_marks(
        event_ornaments,
        state.bar.measure_ornaments if note else [],
        state.pending.ornaments,
    )
    event_technical = _unique_marks(list(event.technical), state.pending.technical)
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


def _connect_slide(state: ScoreState, event: Event, token: _Token | None) -> None:
    if state.pending.slide:
        event.slide_stop = True
        state.pending.slide = False
        state.pending.slide_token = None
    if event.slide_stop and event.kind != "note":
        raise _contextual_syntax_error(token, msg("diagnostic.slideRest"))
    if (
        event.slide_stop
        and state.bar.lane in state.errors.playback_disconnected_lanes
        and state.bar.lane not in state.links.last_pitched_by_lane
    ):
        event.slide_stop = False
    if event.slide_stop:
        lane_last_pitched = state.links.last_pitched_by_lane.get(state.bar.lane)
        if lane_last_pitched is None:
            raise _contextual_syntax_error(token, msg("diagnostic.slideStart"))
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


def _connect_arcs(state: ScoreState, event: Event, token: _Token | None) -> None:
    _match_slur_lane(state, event)
    if state.errors.connections_uncertain:
        _check_unmatched_links(state, event, token)
    if event.slur_start:
        state.links.open_slur_by_lane[state.bar.lane] = True
    if event.slur_stop and state.links.open_slur_by_lane.get(state.bar.lane):
        state.links.open_slur_by_lane[state.bar.lane] = False

    # 延音线只在同一声线中跨小节传播。
    if state.links.open_tie_by_lane.get(state.bar.lane) and not event.tie_stop:
        event.tie_stop = True
    if event.tie_start:
        state.links.open_tie_by_lane[state.bar.lane] = True
    elif event.tie_stop:
        state.links.open_tie_by_lane[state.bar.lane] = False


def append_event(
    state: ScoreState, event: Event, raw: str, token: _Token | None = None
) -> None:
    """把待决记号附到事件上，按所属声线完成连线与滑音配对。"""

    _attach_grace_and_trill(state, event)
    event.source_token = raw
    if token is not None:
        event.source_start_utf16 = token.start_utf16
        event.source_end_utf16 = token.end_utf16
    event.start = state.bar.cursor

    _apply_marks(state, event)
    _connect_slide(state, event, token)
    _connect_arcs(state, event, token)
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
    if token is not None:
        remember_measure_token(state, token)
    state.repeat.repeat_applied_backward = False
    state.bar.events.append(event)
    state.bar.event_lanes.append(state.bar.lane)
    state.bar.events_in_current_lane += 1
    state.bar.cursor += event.duration
    if event.kind == "note":
        state.links.last_pitched_by_lane[state.bar.lane] = event
        state.errors.playback_disconnected_lanes.discard(state.bar.lane)


def _attach_grace(state: ScoreState, event: Event) -> None:
    for position, target in (
        ("before", event.grace_before),
        ("after", event.grace_after),
    ):
        if position in state.pending.grace:
            if target:
                raise _contextual_syntax_error(
                    state.pending.grace_token, msg("diagnostic.graceDuplicate")
                )
            target.extend(state.pending.grace[position])


def _match_slur_lane(state: ScoreState, event: Event) -> None:
    if event.slur_stop and not state.links.open_slur_by_lane.get(state.bar.lane):
        openings = [
            lane for lane, active in state.links.open_slur_by_lane.items() if active
        ]
        if len(openings) == 1:
            state.links.open_slur_by_lane[openings[0]] = False
            state.links.open_slur_by_lane[state.bar.lane] = True


def _check_unmatched_links(
    state: ScoreState, event: Event, token: _Token | None
) -> None:
    if (
        event.slur_stop
        and not event.slur_start
        and not state.links.open_slur_by_lane.get(state.bar.lane)
    ):
        raise _contextual_syntax_error(token, msg("diagnostic.slurStart"))
    if (
        event.tie_stop
        and not event.tie_start
        and not state.links.open_tie_by_lane.get(state.bar.lane)
    ):
        raise _contextual_syntax_error(token, msg("diagnostic.tieStart"))
