"""按阅读顺序将词元串构建成小节，跨小节状态只在边界处推进。"""

from __future__ import annotations

import re
from dataclasses import replace
from fractions import Fraction

from ...models.common.types import (
    normalize_instrument_profile,
)
from ...models.score import (
    DEFAULT_TEMPO,
    DocumentState,
    Event,
    GracePosition,
    JianpuPitch,
    JianpuScore,
    Measure,
    SlideDirection,
    TextBlock,
)
from ...models.syntax.schemas import (
    SyntaxDiagnostic,
)
from ..constants import DYNAMICS
from ..endings import normalize_ending_number
from ..jianpu_tokens import (
    MAX_MULTI_REST_MEASURES,
    multi_rest_count,
)
from ..performance_marks import (
    mark_for_token,
    normalize_event_marks,
)
from ..pitch_spelling import jianpu_pitch_to_written
from .lexer import (
    _is_tempo_token,
    _key_signature_value,
    _parse_tempo_token,
    _time_signature_value,
)
from .lyrics import _apply_lyrics
from .notation_types import (
    _ENDING_CLOSE_TOKENS,
    _ENDING_DISCONTINUE_TOKEN,
    _ENDING_OPEN_PATTERN,
    JianpuOptions,
    JianpuSyntaxError,
    _contextual_syntax_error,
    _LyricLine,
    _syntax_error,
    _Token,
    _utf16_length,
)
from .parse_events import (
    _append_unique_mark,
    _apply_inline_marks,
    _consume_tuplet_inline_marks,
    _mark_kind_name,
    _measure_level_mark,
    _ornament_name,
    _parse_event_token,
    _parse_grace_mark,
    _set_slide_direction,
    _unique_marks,
    _validate_instrument_mark_target,
)
from .parse_tuplets import _is_tuplet_token, _parse_tuplet_token
from .recovery import (
    _normalize_parsed_measure,
    _playback_structure_token,
    _playback_token_duration,
    _PreviewRecovery,
)


def _parse_score_tokens(
    options: JianpuOptions,
    token_lines: list[_Token],
    lyrics: list[_LyricLine],
    *,
    title: str | None = None,
    initial_tempo: int = DEFAULT_TEMPO,
    initial_key: str | None = None,
    initial_beats: int | None = None,
    initial_beat_type: int | None = None,
    recovery: _PreviewRecovery | None = None,
    close_open_ending: bool = True,
    document_state: DocumentState | None = None,
) -> JianpuScore:
    if title is not None and options.title is None:
        options.title = title
    initial_key = options.key if initial_key is None else initial_key
    initial_beats = options.beats if initial_beats is None else initial_beats
    initial_beat_type = (
        options.beat_type if initial_beat_type is None else initial_beat_type
    )
    score = JianpuScore(
        title=options.title,
        target_key=initial_key,
        source_key=initial_key,
        beats=initial_beats,
        beat_type=initial_beat_type,
        tempo=options.tempo,
        instrument_profile=options.instrument_profile,
    )

    current_events: list[Event] = []
    current_blocks: list[TextBlock] = []
    cursor = Fraction(0, 1)
    pending_dynamic: str | None = None
    pending_articulations: list[str] = []
    pending_ornaments: list[str] = []
    pending_technical: list[str] = []
    pending_grace: dict[GracePosition, list[JianpuPitch]] = {}
    pending_grace_token: _Token | None = None
    pending_trill_start = False
    pending_trill_stop = False
    pending_trill_token: _Token | None = None
    pending_slide = False
    measure_articulations: list[str] = []
    measure_ornaments: list[str] = []
    pending_repeat_count: int = 1
    repeat_applied_backward = False
    measure_number = 1
    next_repeat_start = False
    # 跳房子：pending_ending_start 复刻 next_repeat_start 的生命周期
    # （空小节吞并/backward *N 早退路径不清空，真正产出小节后才复位）；
    # open_ending 是当前开着（未闭合）的房子编号；used_ending_numbers 在
    # |:、|| 与 {.} 处清空，用于同一反复组内的编号重复诊断。
    pending_ending_start: str | None = None
    pending_ending_token: _Token | None = None
    open_ending: str | None = None
    used_ending_numbers: set[str] = set()
    auto_closed_ending_index: int | None = None
    # 嵌套反复 warning 挂到 |: 引入的小节上；flush_measure 在小节落位时写入
    # （warnings 字典在小节追加时被覆盖，提前写入会被清空）。
    pending_nested_repeat_token: _Token | None = None
    current_key = initial_key
    current_beats = initial_beats
    current_beat_type = initial_beat_type
    current_tempo = options.tempo or initial_tempo
    tempo_explicit = options.tempo is not None
    pending_slide_token: _Token | None = None
    skip_empty_bar_after_repeat_end = False
    measure_source_start_utf16: int | None = None
    # 声线（& 分隔）：cursor 始终跟踪当前声线；跨小节的连音线/连线/滑音
    # 状态按声线隔离，避免 lane 1 末尾的 tie 错误地连到 lane 2 开头。
    current_lane = 1
    current_event_lanes: list[int] = []
    events_in_current_lane = 0
    open_slur_by_lane: dict[int, bool] = {}
    open_tie_by_lane: dict[int, bool] = {}
    last_pitched_by_lane: dict[int, Event] = {}
    # 诊断定位：小节首个 token（超拍等小节级错误指向小节开头而非小节线），
    # 以及每条声线的引入 & token（空声线错误的定位点）。
    measure_first_token: _Token | None = None
    lane_separator_tokens: dict[int, _Token] = {}

    discarding = False
    discarded_duration: Fraction | None = None
    playback_disconnected_lanes: set[int] = set()
    connections_uncertain = False
    slide_undo: list[tuple[Event, bool, SlideDirection | None]] = []

    def flush_measure(
        *,
        preserve_empty: bool = False,
        boundary_token: _Token | None = None,
    ) -> None:
        nonlocal \
            current_events, \
            current_blocks, \
            cursor, \
            measure_number, \
            next_repeat_start, \
            pending_ending_start, \
            pending_ending_token, \
            pending_nested_repeat_token, \
            open_ending, \
            measure_articulations, \
            measure_ornaments, \
            pending_repeat_count, \
            repeat_applied_backward, \
            measure_source_start_utf16, \
            current_lane, \
            current_event_lanes, \
            events_in_current_lane, \
            measure_first_token, \
            lane_separator_tokens

        def reset_lane_state() -> None:
            nonlocal current_lane, current_event_lanes, events_in_current_lane
            nonlocal measure_first_token, lane_separator_tokens
            current_lane = 1
            current_event_lanes = []
            events_in_current_lane = 0
            measure_first_token = None
            lane_separator_tokens = {}

        def lane_error_token(lane: int, fallback: _Token | None) -> _Token | None:
            """小节级声线错误的定位 token：行列指向小节开头，范围覆盖整小节
            （这样 validate 的 mask 重试会遮蔽整个出错小节，不会因只遮蔽
            小节线而把内容并入下一行小节、级联出重复的错位诊断）。
            """
            base = measure_first_token or fallback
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
                start_utf16=measure_source_start_utf16,
                end_utf16=end_utf16,
                measure=fallback.measure if fallback is not None else base.measure,
            )

        if current_lane > 1 and events_in_current_lane == 0:
            separator = lane_separator_tokens.get(current_lane)
            raise _contextual_syntax_error(
                separator or boundary_token,
                f"声线分隔符 & 之后的第 {current_lane} 声线不能为空",
            )
        if not current_events and not current_blocks:
            reset_lane_state()
            if repeat_applied_backward:
                repeat_applied_backward = False
                measure_articulations = []
                measure_ornaments = []
                measure_source_start_utf16 = None
                return
            if preserve_empty:
                current_events = [
                    Event(
                        kind="rest",
                        duration=Fraction(current_beats * 4, current_beat_type),
                        start=Fraction(0, 1),
                        generated=True,
                        hidden=True,
                        measure_rest=True,
                    )
                ]
                current_event_lanes = [1]
                if measure_source_start_utf16 is None and boundary_token is not None:
                    measure_source_start_utf16 = boundary_token.start_utf16
            else:
                measure_articulations = []
                measure_ornaments = []
                measure_source_start_utf16 = None
                return
        # 全小节休止的时值由当前拍号决定。每条声线可以各自拥有一个
        # 全小节休止符，但它不能与同一声线的其他内容混排。
        for lane in range(1, current_lane + 1):
            indexes = [
                index
                for index, event_lane in enumerate(current_event_lanes)
                if event_lane == lane
            ]
            rests = [
                current_events[index]
                for index in indexes
                if current_events[index].measure_rest
            ]
            if not rests:
                continue
            if len(indexes) != 1:
                error = _contextual_syntax_error(
                    lane_error_token(lane, boundary_token),
                    "全小节休止符 w0 必须独占当前声线，不能与其他音符或休止符混用",
                )
                if recovery is None or not recovery.playback:
                    raise error
                recovery.failed(len(score.measures), error, local=True)
                mute_playback_lane(lane)
                continue
            rests[0].start = Fraction(0, 1)
            rests[0].duration = Fraction(current_beats * 4, current_beat_type)

        # 多声线小节：为所有事件打上 voice 标签（声线序号），
        # 并严格校验每条声线不超出小节时值（对齐是 & 语法的前提）。
        if current_lane > 1:
            for event, lane in zip(current_events, current_event_lanes, strict=True):
                event.voice = str(lane)
            target = Fraction(current_beats * 4, current_beat_type)
            lane_ends: dict[int, Fraction] = {}
            for event, lane in zip(current_events, current_event_lanes, strict=True):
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
                    for event in current_events
                    if event.source_end_utf16 is not None
                ),
                default=measure_source_start_utf16,
            )
        )
        measure = Measure(
            source_number=str(measure_number),
            duration=Fraction(current_beats * 4, current_beat_type),
            events=current_events,
            text_blocks=current_blocks,
            beats_per_measure=current_beats,
            beat_type=current_beat_type,
            tempo=current_tempo,
            source_key=current_key,
            target_key=current_key,
            repeat_start=next_repeat_start,
            repeat_count=pending_repeat_count,
            ending_start=pending_ending_start,
            source_start_utf16=measure_source_start_utf16,
            source_end_utf16=source_end_utf16,
        )
        _normalize_parsed_measure(measure)
        if recovery is not None:
            recovery.profiles[len(score.measures)] = options.instrument_profile
            recovery.warnings[len(score.measures)] = list(
                recovery.context_warnings.values()
            )
            if pending_nested_repeat_token is not None:
                warning_token = pending_nested_repeat_token
                recovery.warnings[len(score.measures)].append(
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
        score.measures.append(measure)
        slide_undo.clear()
        current_events = []
        current_blocks = []
        cursor = Fraction(0, 1)
        measure_number += 1
        next_repeat_start = False
        if pending_ending_start is not None:
            open_ending = pending_ending_start
        pending_ending_start = None
        pending_ending_token = None
        pending_nested_repeat_token = None
        measure_articulations = []
        measure_ornaments = []
        pending_repeat_count = 1
        measure_source_start_utf16 = None
        reset_lane_state()

    def append_event(event: Event, raw: str, token: _Token | None = None) -> None:
        nonlocal \
            cursor, \
            pending_dynamic, \
            pending_articulations, \
            pending_ornaments, \
            pending_technical, \
            pending_grace_token, \
            pending_trill_start, \
            pending_trill_stop, \
            pending_trill_token, \
            pending_slide, \
            pending_slide_token, \
            repeat_applied_backward, \
            measure_source_start_utf16, \
            events_in_current_lane, \
            measure_first_token
        event.trill_start = event.trill_start or pending_trill_start
        event.trill_stop = event.trill_stop or pending_trill_stop
        if pending_trill_start:
            event.ornaments = _unique_marks(list(event.ornaments), ["trill-mark"])
        pending_trill_start = False
        pending_trill_stop = False
        pending_trill_token = None
        if pending_grace:
            if event.kind != "note":
                raise _contextual_syntax_error(
                    pending_grace_token, "倚音标记后必须跟随音符，不能跟随休止符"
                )
            for position, target in (
                ("before", event.grace_before),
                ("after", event.grace_after),
            ):
                if position in pending_grace:
                    if target:
                        raise _contextual_syntax_error(
                            pending_grace_token, "同一个音符的同侧倚音须合并为一组"
                        )
                    target.extend(pending_grace[position])
        pending_grace.clear()
        pending_grace_token = None
        event.source_token = raw
        if token is not None:
            event.source_start_utf16 = token.start_utf16
            event.source_end_utf16 = token.end_utf16
        event.start = cursor
        if pending_dynamic and event.dynamic is None:
            event.dynamic = pending_dynamic
            pending_dynamic = None
        event_articulations = list(
            event.articulations or ([event.articulation] if event.articulation else [])
        )
        event_ornaments = list(event.ornaments)
        event_technical = list(event.technical)
        if event.kind == "note":
            event_articulations = _unique_marks(
                event_articulations, measure_articulations, pending_articulations
            )
            event_ornaments = _unique_marks(
                event_ornaments, measure_ornaments, pending_ornaments
            )
            event_technical = _unique_marks(event_technical, pending_technical)
        else:
            event_articulations = _unique_marks(
                event_articulations, pending_articulations
            )
            event_ornaments = _unique_marks(event_ornaments, pending_ornaments)
            event_technical = _unique_marks(event_technical, pending_technical)
        if event_articulations:
            event.articulations = event_articulations
            event.articulation = event_articulations[0]
        if event_ornaments:
            event.ornaments = event_ornaments
        if event_technical:
            event.technical = event_technical
        pending_articulations = []
        pending_ornaments = []
        pending_technical = []
        if pending_slide:
            event.slide_stop = True
            pending_slide = False
            pending_slide_token = None
        if event.slide_stop and event.kind != "note":
            raise _contextual_syntax_error(
                token, "连线滑音 ^lh 后必须跟随音符，不能跟休止符"
            )
        if (
            event.slide_stop
            and current_lane in playback_disconnected_lanes
            and current_lane not in last_pitched_by_lane
        ):
            event.slide_stop = False
        if event.slide_stop:
            lane_last_pitched = last_pitched_by_lane.get(current_lane)
            if lane_last_pitched is None:
                raise _contextual_syntax_error(
                    token, "连线滑音 ^lh 前没有可连接的起始音"
                )
            if recovery is not None:
                slide_undo.append(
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
                instrument_profile=options.instrument_profile,
                token=token,
            )
        if connections_uncertain:
            if (
                event.slur_stop
                and not event.slur_start
                and not open_slur_by_lane.get(current_lane)
            ):
                raise _contextual_syntax_error(
                    token, "此前小节有语法错误，连音线的起点不可确定"
                )
            if (
                event.tie_stop
                and not event.tie_start
                and not open_tie_by_lane.get(current_lane)
            ):
                raise _contextual_syntax_error(
                    token, "此前小节有语法错误，延音线的起点不可确定"
                )
        if event.slur_start:
            open_slur_by_lane[current_lane] = True
        if event.slur_stop and open_slur_by_lane.get(current_lane):
            open_slur_by_lane[current_lane] = False
        # Propagate tie across measures: if a previous note had tie_start,
        # the next note automatically receives tie_stop even without explicit ~
        # （按声线隔离：lane 1 末尾的 tie 只连到下一小节的 lane 1）
        if open_tie_by_lane.get(current_lane) and not event.tie_stop:
            event.tie_stop = True
        if event.tie_start:
            open_tie_by_lane[current_lane] = True
        elif event.tie_stop:
            open_tie_by_lane[current_lane] = False
        for pitch in event.pitches:
            if pitch.accidental_text in {"n", "♮"}:
                _step, key_alter, _octave = jianpu_pitch_to_written(
                    pitch.degree,
                    Fraction(0, 1),
                    pitch.octave,
                    current_key,
                )
                pitch.accidental = -key_alter
        normalize_event_marks(event)
        _validate_instrument_mark_target(event, options.instrument_profile, token=token)
        if measure_source_start_utf16 is None and token is not None:
            measure_source_start_utf16 = token.start_utf16
            measure_first_token = token
        repeat_applied_backward = False
        current_events.append(event)
        current_event_lanes.append(current_lane)
        events_in_current_lane += 1
        cursor += event.duration
        if event.kind == "note":
            last_pitched_by_lane[current_lane] = event
            playback_disconnected_lanes.discard(current_lane)

    def remember_measure_token(token: _Token) -> None:
        nonlocal measure_source_start_utf16, measure_first_token
        if measure_source_start_utf16 is None:
            measure_source_start_utf16 = token.start_utf16
            measure_first_token = token

    def recover_measure(boundary: _Token | None) -> None:
        nonlocal current_events, current_blocks, current_lane, events_in_current_lane
        nonlocal cursor, pending_dynamic, pending_slide, pending_slide_token, discarding
        nonlocal pending_grace_token
        nonlocal pending_trill_start, pending_trill_stop, pending_trill_token
        nonlocal repeat_applied_backward, connections_uncertain
        connections_uncertain = True
        for event, slide_start, direction in slide_undo:
            event.slide_start = slide_start
            event.slide_direction = direction
        slide_undo.clear()
        current_events = []
        current_blocks = []
        current_lane = 1
        events_in_current_lane = 0
        cursor = Fraction(0)
        pending_dynamic = None
        pending_articulations.clear()
        pending_ornaments.clear()
        pending_technical.clear()
        pending_grace.clear()
        pending_grace_token = None
        pending_trill_start = False
        pending_trill_stop = False
        pending_trill_token = None
        pending_slide = False
        pending_slide_token = None
        open_slur_by_lane.clear()
        open_tie_by_lane.clear()
        last_pitched_by_lane.clear()
        repeat_applied_backward = False
        flush_measure(preserve_empty=True, boundary_token=boundary)
        discarding = False

    def mute_playback_lane(lane: int, *, known_duration: bool = False) -> None:
        nonlocal current_events, current_event_lanes, cursor, events_in_current_lane
        nonlocal pending_dynamic, pending_slide, pending_slide_token
        nonlocal pending_grace_token
        nonlocal pending_trill_start, pending_trill_stop, pending_trill_token
        assert recovery is not None
        recovery.muted_lanes.setdefault(len(score.measures), set()).add(lane)
        # Before flush_measure, w0 still carries its lexical duration (four
        # quarters), which may not match the current meter.
        if any(
            event.measure_rest and number == lane
            for event, number in zip(current_events, current_event_lanes, strict=True)
        ):
            known_duration = False
        kept = [
            (event, number)
            for event, number in zip(current_events, current_event_lanes, strict=True)
            if number != lane
        ]
        current_events = [event for event, _ in kept]
        current_event_lanes = [number for _, number in kept]
        duration = Fraction(current_beats * 4, current_beat_type)
        if known_duration:
            duration = max(duration, cursor)
        rest = Event(
            kind="rest",
            duration=duration,
            start=Fraction(0),
            generated=True,
            hidden=True,
            measure_rest=not known_duration,
        )
        current_events.append(rest)
        current_event_lanes.append(lane)
        open_slur_by_lane.pop(lane, None)
        open_tie_by_lane.pop(lane, None)
        last_pitched_by_lane.pop(lane, None)
        playback_disconnected_lanes.add(lane)
        if lane == current_lane:
            cursor = rest.duration
            events_in_current_lane = 1
            pending_dynamic = None
            pending_articulations.clear()
            pending_ornaments.clear()
            pending_technical.clear()
            pending_grace.clear()
            pending_grace_token = None
            pending_trill_start = pending_trill_stop = False
            pending_trill_token = None
            pending_slide = False
            pending_slide_token = None

    def finish_playback_lane() -> None:
        # The fallback rest already occupies the meter. Preserve a longer span
        # only when every rhythmic token in the discarded lane was determinate.
        if discarded_duration is None:
            return
        target = Fraction(current_beats * 4, current_beat_type)
        if discarded_duration > target:
            rest = current_events[-1]
            rest.measure_rest = False
            rest.duration = discarded_duration

    last_multi_rest_end = 0
    for token_index, token in enumerate(token_lines):
        raw = token.value
        boundary = raw in {"|", "||", "|:", ":|"} or raw.startswith("|*")
        if discarding and recovery is not None and recovery.playback:
            if raw == "&" or boundary:
                finish_playback_lane()
                discarding = False
            elif re.fullmatch(r"\*\d+", raw):
                pending_repeat_count = max(1, int(raw[1:]))
                continue
            elif _playback_structure_token(raw):
                raise JianpuSyntaxError(token, "错误声线中存在无法安全恢复的谱面结构")
            elif "|" in raw or "&" in raw:
                raise JianpuSyntaxError(token, "无法确定错误声线的小节边界")
            else:
                if discarded_duration is not None:
                    duration = _playback_token_duration(token)
                    discarded_duration = (
                        None if duration is None else discarded_duration + duration
                    )
                continue
        if discarding:
            if re.fullmatch(r"\*\d+", raw):
                pending_repeat_count = max(1, int(raw[1:]))
            if not boundary:
                continue
            recover_measure(token)
            if raw == "|:":
                next_repeat_start = True
                used_ending_numbers.clear()
                remember_measure_token(token)
            elif raw == ":|":
                score.measures[-1].repeat_end = True
                if open_ending is not None:
                    # 镜像正常路径：:| 闭合跨遮蔽区开着的房子。
                    score.measures[-1].ending_stop = open_ending
                    open_ending = None
                    auto_closed_ending_index = token_index
                skip_empty_bar_after_repeat_end = True
            continue
        try:
            if recovery is not None and token.start_utf16 in recovery.lexical_errors:
                raise recovery.lexical_errors[token.start_utf16]
            if (
                skip_empty_bar_after_repeat_end
                and raw not in {"|", "||"}
                and _ENDING_OPEN_PATTERN.fullmatch(raw) is None
                and raw not in _ENDING_CLOSE_TOKENS
            ):
                # 房子记号不解除“:| 之后空小节吞并”状态：{2.} | 的空小节
                # 被吞掉，房子挂到下一个真正产出的小节（复刻 |: 语义，
                # 并与小节号估算路径的非内容 token 豁免对齐）。
                skip_empty_bar_after_repeat_end = False
            if (
                recovery is not None
                and not recovery.playback
                and raw.startswith("instrument=")
            ):
                options.instrument_profile = normalize_instrument_profile(
                    raw.split("=", 1)[1]
                )
                recovery.setting_valid("乐器模式")
                continue
            key_signature = _key_signature_value(raw)
            if key_signature is not None:
                if current_events:
                    raise _syntax_error(
                        token,
                        f"调号 {raw} 必须写在该小节音符之前，不能写在音符后面。"
                        "请把调号移到小节开头或紧跟在小节线 | 之后。",
                    )
                if score.measures and not token.standalone_line:
                    remember_measure_token(token)
                if recovery is not None:
                    recovery.setting_valid("调号")
                current_key = key_signature
                continue
            if _is_tempo_token(raw):
                if current_events:
                    raise _syntax_error(
                        token,
                        f"速度 {raw} 必须写在该小节音符之前，不能写在音符后面。"
                        "请把速度移到小节开头或紧跟在小节线 | 之后。",
                    )
                if score.measures and not token.standalone_line:
                    remember_measure_token(token)
                current_tempo = _parse_tempo_token(token)
                tempo_explicit = True
                if recovery is not None:
                    recovery.setting_valid("速度")
                continue
            time_signature = _time_signature_value(raw)
            if time_signature is not None:
                if current_events:
                    raise _syntax_error(
                        token,
                        f"拍号 {raw} 必须写在该小节音符之前，不能写在音符后面。"
                        "请把拍号移到小节开头或紧跟在小节线 | 之后。",
                    )
                if score.measures and not token.standalone_line:
                    remember_measure_token(token)
                if recovery is not None:
                    recovery.setting_valid("拍号")
                current_beats, current_beat_type = time_signature
                continue
            if re.fullmatch(r"\d+/\d+", raw):
                raise _syntax_error(token, f"拍号无效：{raw}，分子分母必须为正整数")
            if raw == "&":
                if pending_grace:
                    raise _contextual_syntax_error(
                        pending_grace_token, "倚音标记后必须跟随同一声线的主音"
                    )
                # 声线分隔：结束当前声线，下一条声线从小节起点重新开始计时。
                if not current_event_lanes:
                    raise _syntax_error(
                        token,
                        "声线分隔符 & 不能出现在小节开头，请先写第 1 声线的内容",
                    )
                if events_in_current_lane == 0:
                    raise _syntax_error(
                        token, "声线分隔符 & 不能连续出现，每条声线至少一个事件"
                    )
                if pending_slide:
                    raise _syntax_error(token, "连线滑音 ^lh 不能跨声线连接")
                current_lane += 1
                lane_separator_tokens[current_lane] = token
                events_in_current_lane = 0
                cursor = Fraction(0, 1)
                continue
            if raw.startswith("|*"):
                count = multi_rest_count(raw)
                if not count:
                    raise _syntax_error(
                        token, f"多小节休止的小节数须为 2–{MAX_MULTI_REST_MEASURES}"
                    )
                if (
                    not current_events
                    or any(
                        event.source_token != "w0"
                        or not event.measure_rest
                        or event.dynamic
                        or event.articulations
                        or event.ornaments
                        or event.technical
                        or event.grace_before
                        or event.grace_after
                        for event in current_events
                    )
                    or current_blocks
                    or pending_repeat_count != 1
                    or next_repeat_start
                    or pending_ending_start
                    or open_ending
                    or measure_articulations
                    or measure_ornaments
                    or pending_slide
                    or pending_grace
                    or pending_trill_start
                    or pending_trill_stop
                    or pending_dynamic
                    or pending_articulations
                    or pending_ornaments
                    or pending_technical
                ):
                    raise _syntax_error(
                        token, "多小节休止须写成 w0 |*N，各声线须同时全小节休止"
                    )
                flush_measure(boundary_token=token)
                first_rest = score.measures[-1]
                first_rest.multi_rest_count = count
                for _ in range(count - 1):
                    continuation = replace(
                        first_rest,
                        source_number=str(measure_number),
                        display_measure_number=measure_number,
                        events=[replace(event) for event in first_rest.events],
                        beats=[],
                        text_blocks=[],
                        validation_errors=[],
                        tempo_declared=False,
                        multi_rest_count=1,
                    )
                    _normalize_parsed_measure(continuation)
                    if recovery is not None:
                        recovery.profiles[len(score.measures)] = (
                            options.instrument_profile
                        )
                    score.measures.append(continuation)
                    measure_number += 1
                last_multi_rest_end = len(score.measures)
                continue
            if raw in {"|", "||"}:
                flush_measure(
                    preserve_empty=not skip_empty_bar_after_repeat_end,
                    boundary_token=token,
                )
                skip_empty_bar_after_repeat_end = False
                if raw == "||":
                    # 双小节线是房子的自动闭合点之一，同时结束当前反复组编号作用域。
                    if score.measures:
                        score.measures[-1].section_end = True
                    if open_ending is not None and score.measures:
                        score.measures[-1].ending_stop = open_ending
                        open_ending = None
                        auto_closed_ending_index = token_index
                    used_ending_numbers.clear()
                continue
            if raw == "|:":
                flush_measure(boundary_token=token)
                next_repeat_start = True
                used_ending_numbers.clear()
                if recovery is not None and open_ending is not None:
                    # 嵌套反复（房子内出现新的 |:）：播放只能线性展开。
                    # warning 延迟到 |: 引入的小节落位时写入，避免被
                    # flush_measure 的 warnings 覆盖清掉。
                    pending_nested_repeat_token = token
                remember_measure_token(token)
                continue
            if raw == ":|":
                flush_measure(boundary_token=token)
                if score.measures and len(score.measures) == last_multi_rest_end:
                    raise _syntax_error(token, "多小节休止不能承载反复结束标记")
                if score.measures:
                    score.measures[-1].repeat_end = True
                    if open_ending is not None:
                        # :| 是 1 房子的典型闭合点；注意 repeat_end 的既有语义
                        # 允许附着在更早的小节上（空小节被吞并），房子闭合同理。
                        score.measures[-1].ending_stop = open_ending
                        open_ending = None
                        auto_closed_ending_index = token_index
                skip_empty_bar_after_repeat_end = True
                continue
            if re.fullmatch(r"\*\d+", raw):
                repeat_count = max(1, int(raw[1:]))
                if (
                    not current_events
                    and not current_blocks
                    and score.measures
                    and not next_repeat_start
                ):
                    if len(score.measures) == last_multi_rest_end:
                        raise _syntax_error(token, "多小节休止不能叠加小节反复次数")
                    previous = score.measures[-1]
                    previous.repeat_count = repeat_count
                    if token.end_utf16 is not None and (
                        previous.source_end_utf16 is None
                        or token.end_utf16 > previous.source_end_utf16
                    ):
                        previous.source_end_utf16 = token.end_utf16
                    repeat_applied_backward = True
                else:
                    remember_measure_token(token)
                    pending_repeat_count = repeat_count
                continue

            ending_open = _ENDING_OPEN_PATTERN.fullmatch(raw)
            if ending_open is not None:
                if current_events or current_blocks:
                    raise _syntax_error(
                        token,
                        f"房子标记 {raw} 必须写在小节第一个音符之前，"
                        "请把它移到小节开头或紧跟在小节线 | 之后。",
                    )
                if pending_ending_start is not None:
                    raise _syntax_error(
                        token,
                        f"房子标记 {raw} 之前没有任何小节内容："
                        "相邻的两栋房子之间至少要有一个小节。",
                    )
                number = normalize_ending_number(ending_open.group(1))
                previous = score.measures[-1] if score.measures else None
                continues_after_repeat = (
                    previous is not None
                    and previous.repeat_end
                    and (previous.ending_stop or previous.ending_discontinue) == number
                )
                if number in used_ending_numbers and not continues_after_repeat:
                    raise _syntax_error(
                        token,
                        f"房子编号 {number.replace(',', ', ')} 在同一反复组内重复；"
                        "请改用递增编号，或在 || 之后开始新的段落。",
                    )
                if open_ending is not None and score.measures:
                    # 自动闭合：下一栋房子出现时，前房子在前一小节结束。
                    score.measures[-1].ending_stop = open_ending
                    open_ending = None
                remember_measure_token(token)
                pending_ending_start = number
                pending_ending_token = token
                used_ending_numbers.add(number)
                continue
            if raw in _ENDING_CLOSE_TOKENS:
                if current_events or current_blocks or pending_ending_start is not None:
                    raise _syntax_error(
                        token,
                        f"闭房子标记 {raw} 必须紧跟在小节线之后（闭合刚结束的小节），"
                        "不能写在小节内容中间。",
                    )
                previous = score.measures[-1] if score.measures else None
                number = open_ending
                if (
                    raw == _ENDING_DISCONTINUE_TOKEN
                    and previous is not None
                    and auto_closed_ending_index == token_index - 1
                ):
                    number = previous.ending_stop
                if number is None or previous is None:
                    raise _syntax_error(token, f"闭房子标记 {raw} 之前没有开着的房子。")
                if raw == _ENDING_DISCONTINUE_TOKEN:
                    previous.ending_stop = None
                    previous.ending_discontinue = number
                else:
                    previous.ending_stop = number
                open_ending = None
                used_ending_numbers.clear()
                remember_measure_token(token)
                continue
            if raw.startswith("{"):
                raise _syntax_error(
                    token,
                    f"房子标记格式无效：{raw}，正确写法如 {{1.}}、{{2.}}；"
                    "显式闭合用 {.} 或 {~.}。",
                )

            measure_mark = _measure_level_mark(raw)
            if measure_mark is not None:
                remember_measure_token(token)
                kind, mark = measure_mark
                if not mark:
                    raise _syntax_error(
                        token,
                        f"不支持的小节级演奏标记：{raw}。"
                        "请使用 (^l)、(^.)、(^>)、(^r)、(^f)",
                    )
                if current_events:
                    raise _syntax_error(
                        token,
                        f"小节级演奏标记 {raw} 必须写在当前小节第一个音符或休止符之前。",
                    )
                if kind == "ornament":
                    _append_unique_mark(measure_ornaments, mark)
                else:
                    _append_unique_mark(measure_articulations, mark)
                continue
            if raw.startswith("\\"):
                remember_measure_token(token)
                dynamic = raw[1:]
                if dynamic not in DYNAMICS:
                    inline_marks, event_part = _consume_tuplet_inline_marks(raw)
                    if not inline_marks or not event_part:
                        raise _syntax_error(
                            token,
                            f"不支持的力度标记：{raw}，请使用 \\p、\\mp、\\f、\\ff 等",
                        )
                    event_offset = raw.find(event_part)
                    event_token = _Token(
                        event_part,
                        token.line,
                        token.column + event_offset,
                        start_utf16=(
                            token.start_utf16 + _utf16_length(raw[:event_offset])
                            if token.start_utf16 is not None
                            else None
                        ),
                        end_utf16=(
                            token.start_utf16
                            + _utf16_length(raw[:event_offset])
                            + _utf16_length(event_part)
                            if token.start_utf16 is not None
                            else None
                        ),
                        measure=token.measure,
                    )
                    event = _parse_event_token(event_token)
                    _apply_inline_marks(event, inline_marks)
                    append_event(event, raw, token)
                    continue
                pending_dynamic = dynamic
                continue
            if raw.startswith("^zy"):
                raise _syntax_error(
                    token,
                    "旧 ^zy 装饰音缺少独立音高，请改用 ^q{2}、^q{2,3} 或 ^h{2,3}",
                )
            if raw in {"^rl", "^re"}:
                remember_measure_token(token)
                if raw == "^rl":
                    pending_trill_start = True
                else:
                    pending_trill_stop = True
                pending_trill_token = token
                continue
            grace = _parse_grace_mark(raw, token)
            if grace is not None:
                remember_measure_token(token)
                position, pitches = grace
                if position in pending_grace:
                    raise _syntax_error(token, "同一个音符的同侧倚音须合并为一组")
                pending_grace[position] = pitches
                pending_grace_token = token
                continue
            if raw.startswith("^"):
                remember_measure_token(token)
                name = raw[1:]
                if mark_for_token(name) is None and _ornament_name(name) is None:
                    inline_marks, event_part = _consume_tuplet_inline_marks(raw)
                    if not inline_marks or not event_part:
                        raise _syntax_error(token, f"不支持的演奏标记：{raw}")
                    event_offset = raw.find(event_part)
                    event_token = _Token(
                        event_part,
                        token.line,
                        token.column + event_offset,
                        start_utf16=(
                            token.start_utf16 + _utf16_length(raw[:event_offset])
                            if token.start_utf16 is not None
                            else None
                        ),
                        end_utf16=(
                            token.start_utf16
                            + _utf16_length(raw[:event_offset])
                            + _utf16_length(event_part)
                            if token.start_utf16 is not None
                            else None
                        ),
                        measure=token.measure,
                    )
                    event = _parse_event_token(event_token)
                    _apply_inline_marks(event, inline_marks)
                    append_event(event, raw, token)
                    continue
                kind, mark = _mark_kind_name(name)
                if kind == "spanner":
                    pending_slide = True
                    pending_slide_token = token
                    continue
                if kind == "ornament":
                    pending_ornaments.append(mark)
                elif kind == "technical":
                    pending_technical.append(mark)
                else:
                    pending_articulations.append(mark)
                continue
            if _is_tuplet_token(raw):
                for event, source_token in _parse_tuplet_token(token):
                    append_event(event, source_token, token)
                continue

            append_event(_parse_event_token(token), raw, token)

        except JianpuSyntaxError as exc:
            if recovery is None:
                raise
            recovery.failed(len(score.measures), exc)
            remember_measure_token(token)
            if recovery.playback:
                if boundary or "|" in raw or "&" in raw:
                    raise
                duration = (
                    None
                    if any(
                        event.measure_rest and lane == current_lane
                        for event, lane in zip(
                            current_events, current_event_lanes, strict=True
                        )
                    )
                    else _playback_token_duration(token)
                )
                # Tuplets may have appended some notes before a contextual error.
                partial = sum(
                    (
                        event.duration
                        for event, lane in zip(
                            current_events, current_event_lanes, strict=True
                        )
                        if lane == current_lane
                        and event.source_start_utf16 == token.start_utf16
                    ),
                    Fraction(0),
                )
                discarded_duration = (
                    None if duration is None else cursor - partial + duration
                )
                mute_playback_lane(current_lane)
                discarding = True
                continue
            discarding = True
            if boundary:
                recover_measure(token)
                if raw == "|:":
                    next_repeat_start = True
                    used_ending_numbers.clear()
                    remember_measure_token(token)
                elif raw == ":|":
                    score.measures[-1].repeat_end = True
                    if open_ending is not None:
                        score.measures[-1].ending_stop = open_ending
                        open_ending = None
                        auto_closed_ending_index = token_index
                    skip_empty_bar_after_repeat_end = True

    if discarding:
        if recovery is not None and recovery.playback:
            finish_playback_lane()
        else:
            recover_measure(token_lines[-1] if token_lines else None)
    if pending_slide:
        error = _contextual_syntax_error(
            pending_slide_token, "连线滑音 ^lh 后必须跟随目标音符"
        )
        if recovery is None:
            raise error
        index = len(score.measures)
        if not current_events and score.measures:
            index -= 1
        recovery.failed(index, error)
        if recovery.playback:
            if index == len(score.measures):
                mute_playback_lane(current_lane, known_duration=True)
            else:
                recovery.muted_lanes.setdefault(index, set()).add(current_lane)
    if pending_trill_start or pending_trill_stop:
        error = _contextual_syntax_error(
            pending_trill_token, "长颤音起止标记后必须跟随一个音符"
        )
        if recovery is None:
            raise error
        recovery.failed(len(score.measures), error)
        if recovery.playback:
            mute_playback_lane(current_lane, known_duration=True)
        pending_trill_start = False
        pending_trill_stop = False
        pending_trill_token = None
    if pending_grace:
        error = _contextual_syntax_error(
            pending_grace_token, "倚音标记后必须跟随一个主音"
        )
        if recovery is None:
            raise error
        recovery.failed(len(score.measures), error)
        if recovery.playback:
            mute_playback_lane(current_lane, known_duration=True)
        pending_grace.clear()
        pending_grace_token = None
    if current_events or current_blocks or not score.measures:
        try:
            flush_measure()
        except JianpuSyntaxError as exc:
            if recovery is None or recovery.playback:
                raise
            recovery.failed(len(score.measures), exc)
            recover_measure(token_lines[-1] if token_lines else None)

    if pending_ending_start is not None:
        # {N.} 之后没有任何小节内容（房子是空的）。
        error = _contextual_syntax_error(
            pending_ending_token,
            "房子标记 "
            f"{pending_ending_token.value if pending_ending_token else ''} "
            "后没有任何小节内容。",
        )
        if recovery is None:
            raise error
        index = len(score.measures)
        if not current_events and score.measures:
            index -= 1
        recovery.failed(index, error)
    if open_ending is not None and score.measures and close_open_ending:
        # 曲终自动闭合：最后的房子在最后一个小节结束。跨页解析时页边不是
        # 曲终，房子留给下一页续接（见 _stitch_cross_page_endings）。
        score.measures[-1].ending_stop = open_ending
        open_ending = None

    if recovery is not None and recovery.playback:
        _apply_lyrics(score, lyrics)
    elif recovery is not None and recovery.errors and lyrics:
        first_error = min(recovery.errors)
        _apply_lyrics(
            JianpuScore(measures=score.measures[:first_error]),
            lyrics,
            allow_truncated=True,
        )
        diagnostic = recovery.errors[first_error].diagnostic()
        warning = diagnostic.model_copy(
            update={
                "id": "live-lyrics-" + diagnostic.id,
                "severity": "warning",
                "message": "此前小节有语法错误，歌词对齐无法确定，当前预览暂不显示歌词。",
            }
        )
        for index in range(first_error + 1, len(score.measures)):
            recovery.warnings.setdefault(index, []).append(warning)
    else:
        _apply_lyrics(score, lyrics)
    for index, measure in enumerate(score.measures):
        if measure.multi_rest_count > 1 and any(
            block.role == "lyric"
            for bar in score.measures[index : index + measure.multi_rest_count]
            for block in bar.text_blocks
        ):
            error = _contextual_syntax_error(
                next(
                    (
                        token
                        for token in token_lines
                        if token.value.startswith("|*")
                        and token.end_utf16 == measure.source_end_utf16
                    ),
                    None,
                ),
                "多小节休止范围内不能有歌词",
            )
            if recovery is None or recovery.playback:
                raise error
            recovery.failed(index, error)
            measure.multi_rest_count = 1
    current_number = 1
    for measure in score.measures:
        measure.display_number = current_number
        current_number += measure.repeat_count
    if document_state is not None:
        document_state.key = current_key
        document_state.beats = current_beats
        document_state.beat_type = current_beat_type
        document_state.tempo = current_tempo
        document_state.tempo_explicit = document_state.tempo_explicit or tempo_explicit
    return score
