"""各类词元按语法优先级消费一次。错误恢复独立保留小节与声线的时间边界。"""

from __future__ import annotations

import re
from fractions import Fraction

from ...models.common.messages import msg
from ...models.score import (
    DEFAULT_TEMPO,
    DocumentState,
    JianpuScore,
)
from .measures.append_event import append_event
from .measures.bar_tokens import consume_barline, consume_ending, consume_multi_rest
from .measures.finish_measure import flush_measure
from .measures.lyrics import _apply_lyrics
from .measures.mark_tokens import consume_dynamic, consume_mark
from .measures.mute_lane import finish_playback_lane, mute_playback_lane
from .notation_types import (
    _ENDING_CLOSE_TOKENS,
    _ENDING_OPEN_PATTERN,
    JianpuOptions,
    JianpuSyntaxError,
    _contextual_syntax_error,
    _LyricLine,
    _Token,
)
from .syntax.parse_events import _parse_event_token
from .syntax.parse_tuplets import _is_tuplet_token, _parse_tuplet_token
from .measures.recover_bar import recover_boundary, recover_measure
from .measures.recovery import (
    _playback_structure_token,
    _playback_token_duration,
    _PreviewRecovery,
)
from .document.score_headers import consume_header, consume_lane
from .score_state import ScoreState, remember_measure_token


def _discard_token(
    state: ScoreState, token: _Token, token_index: int, boundary: bool
) -> bool:
    """试听恢复到下一条声线，预览恢复到下一个小节。边界本身仍参与正常解析。"""
    raw = token.value
    if (
        state.errors.discarding
        and state.recovery is not None
        and state.recovery.playback
    ):
        if raw == "&" or boundary:
            finish_playback_lane(state)
            state.errors.discarding = False
        elif re.fullmatch(r"\*\d+", raw):
            state.repeat.repeat_count = max(1, int(raw[1:]))
            return True
        elif _playback_structure_token(raw):
            raise JianpuSyntaxError(token, msg("diagnostic.laneRecovery"))
        elif "|" in raw or "&" in raw:
            raise JianpuSyntaxError(token, msg("diagnostic.laneBoundary"))
        else:
            if state.errors.discarded_duration is not None:
                duration = _playback_token_duration(token)
                state.errors.discarded_duration = (
                    None
                    if duration is None
                    else state.errors.discarded_duration + duration
                )
            return True
    if state.errors.discarding:
        if re.fullmatch(r"\*\d+", raw):
            state.repeat.repeat_count = max(1, int(raw[1:]))
        if not boundary:
            return True
        recover_boundary(state, token, token_index)
        return True

    return False


def _consume_token(state: ScoreState, token: _Token, token_index: int) -> None:
    raw = token.value
    if (
        state.recovery is not None
        and token.start_utf16 in state.recovery.lexical_errors
    ):
        raise state.recovery.lexical_errors[token.start_utf16]
    if (
        state.repeat.skip_empty_bar_after_repeat_end
        and raw not in {"|", "||"}
        and _ENDING_OPEN_PATTERN.fullmatch(raw) is None
        and raw not in _ENDING_CLOSE_TOKENS
    ):
        # 房子记号不解除“:| 之后空小节吞并”状态：{2.} | 的空小节
        # 被吞掉，房子挂到下一个真正产出的小节（复刻 |: 语义，
        # 并与小节号估算路径的非内容 token 豁免对齐）。
        state.repeat.skip_empty_bar_after_repeat_end = False
    if (
        consume_header(state, token)
        or consume_lane(state, token)
        or consume_multi_rest(state, token)
        or consume_barline(state, token, token_index)
        or consume_ending(state, token, token_index)
        or consume_dynamic(state, token)
        or consume_mark(state, token)
    ):
        return
    if _is_tuplet_token(raw):
        for event, source_token in _parse_tuplet_token(token):
            append_event(state, event, source_token, token)
        return

    append_event(state, _parse_event_token(token), raw, token)


def _discard_playback_lane(state: ScoreState, token: _Token) -> None:
    duration = (
        None
        if any(
            event.measure_rest and lane == state.bar.lane
            for event, lane in zip(state.bar.events, state.bar.event_lanes, strict=True)
        )
        else _playback_token_duration(token)
    )
    # 连音组可能在报错前写入部分音符，静音时要扣除已写入的时值。
    partial = sum(
        (
            event.duration
            for event, lane in zip(state.bar.events, state.bar.event_lanes, strict=True)
            if lane == state.bar.lane and event.source_start_utf16 == token.start_utf16
        ),
        Fraction(0),
    )
    state.errors.discarded_duration = (
        None if duration is None else state.bar.cursor - partial + duration
    )
    mute_playback_lane(state, state.bar.lane)
    state.errors.discarding = True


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

    state = ScoreState(
        options=options,
        score=score,
        recovery=recovery,
        current_key=initial_key,
        current_beats=initial_beats,
        current_beat_type=initial_beat_type,
        current_tempo=options.tempo or initial_tempo,
        tempo_explicit=options.tempo is not None,
    )
    for token_index, token in enumerate(token_lines):
        raw = token.value
        boundary = raw in {"|", "||", "|:", ":|"} or raw.startswith("|*")

        if state.errors.discarding and _discard_token(
            state, token, token_index, boundary
        ):
            continue
        try:
            _consume_token(state, token, token_index)
        except JianpuSyntaxError as exc:
            if state.recovery is None:
                raise
            state.recovery.failed(len(state.score.measures), exc)
            remember_measure_token(state, token)
            if state.recovery.playback:
                if boundary or "|" in raw or "&" in raw:
                    raise

                _discard_playback_lane(state, token)
                continue
            state.errors.discarding = True
            if boundary:
                recover_boundary(state, token, token_index)

    _finish(state, token_lines, close_open_ending)
    _finalize_lyrics(state, token_lines, lyrics)
    current_number = 1
    for measure in state.score.measures:
        measure.display_number = current_number
        current_number += measure.repeat_count
    if document_state is not None:
        document_state.key = state.current_key
        document_state.beats = state.current_beats
        document_state.beat_type = state.current_beat_type
        document_state.tempo = state.current_tempo
        document_state.tempo_explicit = (
            document_state.tempo_explicit or state.tempo_explicit
        )
    return state.score


def _finish(
    state: ScoreState, token_lines: list[_Token], close_open_ending: bool
) -> None:
    """曲终结算待决记号。跨页继续的房子留待下一页关闭。"""
    if state.errors.discarding:
        if state.recovery is not None and state.recovery.playback:
            finish_playback_lane(state)
        else:
            recover_measure(state, token_lines[-1] if token_lines else None)
    if state.pending.slide:
        error = _contextual_syntax_error(
            state.pending.slide_token, msg("diagnostic.slideTarget")
        )
        if state.recovery is None:
            raise error
        index = len(state.score.measures)
        if not state.bar.events and state.score.measures:
            index -= 1
        state.recovery.failed(index, error)
        if state.recovery.playback:
            if index == len(state.score.measures):
                mute_playback_lane(state, state.bar.lane, known_duration=True)
            else:
                state.recovery.muted_lanes.setdefault(index, set()).add(state.bar.lane)
    if state.pending.trill_start or state.pending.trill_stop:
        error = _contextual_syntax_error(
            state.pending.trill_token, msg("diagnostic.trillTarget")
        )
        if state.recovery is None:
            raise error
        state.recovery.failed(len(state.score.measures), error)
        if state.recovery.playback:
            mute_playback_lane(state, state.bar.lane, known_duration=True)
        state.pending.trill_start = False
        state.pending.trill_stop = False
        state.pending.trill_token = None
    if state.pending.grace:
        error = _contextual_syntax_error(
            state.pending.grace_token, msg("diagnostic.graceTarget")
        )
        if state.recovery is None:
            raise error
        state.recovery.failed(len(state.score.measures), error)
        if state.recovery.playback:
            mute_playback_lane(state, state.bar.lane, known_duration=True)
        state.pending.grace.clear()
        state.pending.grace_token = None
    if state.bar.events or state.bar.blocks or not state.score.measures:
        try:
            flush_measure(state)
        except JianpuSyntaxError as exc:
            if state.recovery is None or state.recovery.playback:
                raise
            state.recovery.failed(len(state.score.measures), exc)
            recover_measure(state, token_lines[-1] if token_lines else None)

    if state.repeat.ending_start is not None:
        # {N.} 之后没有任何小节内容（房子是空的）。
        error = _contextual_syntax_error(
            state.repeat.ending_token,
            msg(
                "diagnostic.endingEmpty",
                value=state.repeat.ending_token.value
                if state.repeat.ending_token
                else "",
            ),
        )
        if state.recovery is None:
            raise error
        index = len(state.score.measures)
        if not state.bar.events and state.score.measures:
            index -= 1
        state.recovery.failed(index, error)
    if (
        state.repeat.open_ending is not None
        and state.score.measures
        and close_open_ending
    ):
        # 曲终自动闭合：最后的房子在最后一个小节结束。跨页解析时页边不是
        # 曲终，房子留给下一页续接（见 _stitch_cross_page_endings）。
        state.score.measures[-1].ending_stop = state.repeat.open_ending
        state.repeat.open_ending = None


def _finalize_lyrics(
    state: ScoreState, token_lines: list[_Token], lyrics: list[_LyricLine]
) -> None:
    """错误小节之后的歌词位置不能由前文推断，避免把歌词错配给后面的音符。"""
    if state.recovery is not None and state.recovery.playback:
        _apply_lyrics(state.score, lyrics)
    elif state.recovery is not None and state.recovery.errors and lyrics:
        first_error = min(state.recovery.errors)
        _apply_lyrics(
            JianpuScore(measures=state.score.measures[:first_error]),
            lyrics,
            allow_truncated=True,
        )
        diagnostic = state.recovery.errors[first_error].diagnostic()
        warning = diagnostic.model_copy(
            update={
                "id": "live-lyrics-" + diagnostic.id,
                "severity": "warning",
                "description": msg("diagnostic.lyricAlignment"),
            }
        )
        for index in range(first_error + 1, len(state.score.measures)):
            state.recovery.warnings.setdefault(index, []).append(warning)
    else:
        _apply_lyrics(state.score, lyrics)
    for index, measure in enumerate(state.score.measures):
        if measure.multi_rest_count > 1 and any(
            block.role == "lyric"
            for bar in state.score.measures[index : index + measure.multi_rest_count]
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
                msg("diagnostic.multiRestLyrics"),
            )
            if state.recovery is None or state.recovery.playback:
                raise error
            state.recovery.failed(index, error)
            measure.multi_rest_count = 1
