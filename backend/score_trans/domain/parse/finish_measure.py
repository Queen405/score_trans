"""落小节时核验声线跨度、整小节休止与反复边界，然后统一推进编号。"""

from __future__ import annotations

from fractions import Fraction

from ...models.score import (
    Event,
    Measure,
)
from ...models.syntax.schemas import (
    SyntaxDiagnostic,
)
from .mute_lane import mute_playback_lane
from .notation_types import (
    _contextual_syntax_error,
    _Token,
)
from .recovery import (
    _normalize_parsed_measure,
)
from .score_state import ScoreState


def flush_measure(
    state: ScoreState,
    *,
    preserve_empty: bool = False,
    boundary_token: _Token | None = None,
) -> None:
    """落小节时核验声线跨度、整小节休止与反复边界，然后统一推进编号。"""

    def reset_lane_state() -> None:
        state.bar.lane = 1
        state.bar.event_lanes = []
        state.bar.events_in_current_lane = 0
        state.bar.measure_first_token = None
        state.bar.lane_separator_tokens = {}

    def lane_error_token(lane: int, fallback: _Token | None) -> _Token | None:
        """小节级声线错误的定位 token：行列指向小节开头，范围覆盖整小节
        （这样 validate 的 mask 重试会遮蔽整个出错小节，不会因只遮蔽
        小节线而把内容并入下一行小节、级联出重复的错位诊断）。
        """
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

    if state.bar.lane > 1 and state.bar.events_in_current_lane == 0:
        separator = state.bar.lane_separator_tokens.get(state.bar.lane)
        raise _contextual_syntax_error(
            separator or boundary_token,
            f"声线分隔符 & 之后的第 {state.bar.lane} 声线不能为空",
        )
    if not state.bar.events and not state.bar.blocks:
        reset_lane_state()
        if state.repeat.repeat_applied_backward:
            state.repeat.repeat_applied_backward = False
            state.bar.measure_articulations = []
            state.bar.measure_ornaments = []
            state.bar.measure_source_start_utf16 = None
            return
        if preserve_empty:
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
            if (
                state.bar.measure_source_start_utf16 is None
                and boundary_token is not None
            ):
                state.bar.measure_source_start_utf16 = boundary_token.start_utf16
        else:
            state.bar.measure_articulations = []
            state.bar.measure_ornaments = []
            state.bar.measure_source_start_utf16 = None
            return
    # 全小节休止的时值由当前拍号决定。每条声线可以各自拥有一个
    # 全小节休止符，但它不能与同一声线的其他内容混排。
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
                lane_error_token(lane, boundary_token),
                "全小节休止符 w0 必须独占当前声线，不能与其他音符或休止符混用",
            )
            if state.recovery is None or not state.recovery.playback:
                raise error
            state.recovery.failed(len(state.score.measures), error, local=True)
            mute_playback_lane(state, lane)
            continue
        rests[0].start = Fraction(0, 1)
        rests[0].duration = Fraction(state.current_beats * 4, state.current_beat_type)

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
                raise _contextual_syntax_error(
                    lane_error_token(lane, boundary_token),
                    f"第 {lane} 声线超拍：实际 {end}，小节时值 {target}。"
                    "请检查 & 分隔的每条声线时长不超过小节总时值。",
                )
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
    if state.recovery is not None:
        state.recovery.profiles[len(state.score.measures)] = (
            state.options.instrument_profile
        )
        state.recovery.warnings[len(state.score.measures)] = list(
            state.recovery.context_warnings.values()
        )
        if state.repeat.nested_repeat_token is not None:
            warning_token = state.repeat.nested_repeat_token
            state.recovery.warnings[len(state.score.measures)].append(
                SyntaxDiagnostic(
                    id=(
                        f"syntax-warning-{warning_token.line}"
                        f"-{warning_token.column}"
                        f"-{warning_token.start_utf16}"
                        f"-{warning_token.end_utf16}"
                    ),
                    message=(
                        "反复开始 |: 出现在跳房子内：当前版本播放时按线性展开，"
                        "不做跳跃。"
                    ),
                    line=warning_token.line,
                    column=warning_token.column,
                    start=warning_token.start_utf16 or 0,
                    end=warning_token.end_utf16 or warning_token.start_utf16 or 0,
                    severity="warning",
                    measure=warning_token.measure,
                )
            )
    state.score.measures.append(measure)
    state.errors.slide_undo.clear()
    state.bar.events = []
    state.bar.blocks = []
    state.bar.cursor = Fraction(0, 1)
    state.bar.measure_number += 1
    state.repeat.next_repeat_start = False
    if state.repeat.ending_start is not None:
        state.repeat.open_ending = state.repeat.ending_start
    state.repeat.ending_start = None
    state.repeat.ending_token = None
    state.repeat.nested_repeat_token = None
    state.bar.measure_articulations = []
    state.bar.measure_ornaments = []
    state.repeat.repeat_count = 1
    state.bar.measure_source_start_utf16 = None
    reset_lane_state()
