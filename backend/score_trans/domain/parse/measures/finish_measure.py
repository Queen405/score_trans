"""落小节时核验声线跨度、整小节休止与反复边界，然后统一推进编号。"""

from __future__ import annotations

from fractions import Fraction

from ....models.common.messages import msg
from ....models.score import (
    Event,
    Measure,
)
from ....models.syntax.schemas import SyntaxDiagnostic
from .mute_lane import finish_playback_lane, mute_playback_lane
from ..notation_types import (
    JianpuSyntaxError,
    _contextual_syntax_error,
    _Token,
)
from .recovery import _normalize_parsed_measure
from ..score_state import MeasureDraft, ScoreState


def _lane_error_token(state: ScoreState, fallback: _Token | None) -> _Token | None:
    """覆盖出错小节的完整范围，防止重试时把其余内容移入下一小节。"""
    base = state.bar.measure_first_token or fallback
    if base is None:
        return None
    end_utf16 = (
        fallback.end_utf16
        if fallback is not None and fallback.end_utf16 is not None
        else base.end_utf16
    )
    return _Token(
        value=base.value,
        line=base.line,
        column=base.column,
        start_utf16=state.bar.measure_source_start_utf16,
        end_utf16=end_utf16,
        measure=fallback.measure if fallback is not None else base.measure,
    )


def _prepare_empty(
    state: ScoreState, preserve_empty: bool, boundary_token: _Token | None
) -> bool:
    if state.repeat.repeat_applied_backward or not preserve_empty:
        state.repeat.repeat_applied_backward = False
        state.bar = MeasureDraft(measure_number=state.bar.measure_number)
        return False
    state.bar.events = [
        Event(
            kind="rest",
            duration=Fraction(state.current_beats * 4, state.current_beat_type),
            start=Fraction(0, 1),
            generated=True,
            hidden=True,
            measure_rest=True,
        )
    ]
    state.bar.event_lanes = [1]
    if state.bar.measure_source_start_utf16 is None and boundary_token is not None:
        state.bar.measure_source_start_utf16 = boundary_token.start_utf16

    return True


def _recover_lane_error(
    state: ScoreState,
    error: JianpuSyntaxError,
    lane: int,
    *,
    known_duration: bool = False,
) -> None:
    if state.recovery is None or not state.recovery.playback:
        raise error
    if state.recovery.errors:
        raise error
    state.recovery.failed(len(state.score.measures), error, local=True)
    mute_playback_lane(state, lane, known_duration=known_duration)
    if known_duration:
        finish_playback_lane(state)


def _check_lanes(state: ScoreState, boundary_token: _Token | None) -> None:
    # 全小节休止的时值由当前拍号决定。每条声线可以各自拥有一个
    # 全小节休止符，但它不能与同一声线的其他内容混排。
    _check_full_rests(state, boundary_token)

    # 多声线小节：为所有事件打上 voice 标签（声线序号），
    # 并严格校验每条声线不超出小节时值（对齐是 & 语法的前提）。
    if state.bar.lane > 1:
        for event, lane in zip(state.bar.events, state.bar.event_lanes, strict=True):
            event.voice = str(lane)
        target = Fraction(state.current_beats * 4, state.current_beat_type)
        lane_ends: dict[int, Fraction] = {}
        for event, lane in zip(state.bar.events, state.bar.event_lanes, strict=True):
            end = (event.start or Fraction(0, 1)) + event.duration
            if end > lane_ends.get(lane, Fraction(0, 1)):
                lane_ends[lane] = end
        for lane, end in sorted(lane_ends.items()):
            if end > target:
                error = _contextual_syntax_error(
                    _lane_error_token(state, boundary_token),
                    msg(
                        "diagnostic.laneOverflow",
                        lane=lane,
                        actual=str(end),
                        target=str(target),
                    ),
                )
                state.errors.discarded_duration = max(
                    state.errors.discarded_duration or Fraction(0), end
                )
                _recover_lane_error(state, error, lane, known_duration=True)


def _build_measure(state: ScoreState, boundary_token: _Token | None) -> Measure:
    source_end_utf16 = (
        boundary_token.end_utf16
        if boundary_token is not None
        else max(
            (
                event.source_end_utf16
                for event in state.bar.events
                if event.source_end_utf16 is not None
            ),
            default=state.bar.measure_source_start_utf16,
        )
    )
    measure = Measure(
        source_number=str(state.bar.measure_number),
        duration=Fraction(state.current_beats * 4, state.current_beat_type),
        events=state.bar.events,
        text_blocks=state.bar.blocks,
        beats_per_measure=state.current_beats,
        beat_type=state.current_beat_type,
        tempo=state.current_tempo,
        source_key=state.current_key,
        target_key=state.current_key,
        repeat_start=state.repeat.next_repeat_start,
        repeat_count=state.repeat.repeat_count,
        ending_start=state.repeat.ending_start,
        source_start_utf16=state.bar.measure_source_start_utf16,
        source_end_utf16=source_end_utf16,
    )
    _normalize_parsed_measure(measure)

    return measure


def _record_diagnostics(state: ScoreState) -> None:
    if state.recovery is None:
        return
    index = len(state.score.measures)
    state.recovery.profiles[index] = state.options.instrument_profile
    state.recovery.warnings[index] = list(state.recovery.context_warnings.values())
    if state.repeat.nested_repeat_token is not None:
        warning_token = state.repeat.nested_repeat_token
        state.recovery.warnings[index].append(
            SyntaxDiagnostic(
                id=(
                    f"syntax-warning-{warning_token.line}"
                    f"-{warning_token.column}"
                    f"-{warning_token.start_utf16}"
                    f"-{warning_token.end_utf16}"
                ),
                message=msg("diagnostic.nestedRepeat"),
                line=warning_token.line,
                column=warning_token.column,
                start=warning_token.start_utf16 or 0,
                end=warning_token.end_utf16 or warning_token.start_utf16 or 0,
                severity="warning",
                measure=warning_token.measure,
            )
        )


def flush_measure(
    state: ScoreState,
    *,
    preserve_empty: bool = False,
    boundary_token: _Token | None = None,
) -> None:
    """落小节时核验声线跨度、整小节休止与反复边界，然后统一推进编号。"""

    if state.bar.lane > 1 and state.bar.events_in_current_lane == 0:
        separator = state.bar.lane_separator_tokens.get(state.bar.lane)
        error = _contextual_syntax_error(
            separator or boundary_token,
            msg("diagnostic.emptyLane", lane=state.bar.lane),
        )
        _recover_lane_error(state, error, state.bar.lane)

    if (
        not state.bar.events
        and not state.bar.blocks
        and not _prepare_empty(state, preserve_empty, boundary_token)
    ):
        return
    _check_lanes(state, boundary_token)
    measure = _build_measure(state, boundary_token)
    _record_diagnostics(state)
    state.score.measures.append(measure)
    if any(not e.generated for e in measure.events):
        state.errors.connections_uncertain = False
    state.errors.slide_undo.clear()

    # 已写入的事件与文字归成品小节所有，下一小节从全新的草稿开始。
    state.bar = MeasureDraft(measure_number=state.bar.measure_number + 1)
    state.repeat.next_repeat_start = False
    if state.repeat.ending_start is not None:
        state.repeat.open_ending = state.repeat.ending_start
    state.repeat.ending_start = None
    state.repeat.ending_token = None
    state.repeat.nested_repeat_token = None

    state.repeat.repeat_count = 1


def _check_full_rests(state: ScoreState, boundary_token: _Token | None) -> None:
    for lane in range(1, state.bar.lane + 1):
        indexes = [
            index
            for index, event_lane in enumerate(state.bar.event_lanes)
            if event_lane == lane
        ]
        rests = [
            state.bar.events[index]
            for index in indexes
            if state.bar.events[index].measure_rest
        ]
        if not rests:
            continue
        if len(indexes) != 1:
            error = _contextual_syntax_error(
                _lane_error_token(state, boundary_token),
                msg("diagnostic.restAlone"),
            )
            if state.recovery is None or not state.recovery.playback:
                raise error
            state.recovery.failed(len(state.score.measures), error, local=True)
            mute_playback_lane(state, lane)
            continue
        rests[0].start = Fraction(0, 1)
        rests[0].duration = Fraction(state.current_beats * 4, state.current_beat_type)
