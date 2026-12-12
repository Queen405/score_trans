"""调拍、速度及声线切换。新声线从小节起拍重新计时。"""

from __future__ import annotations

import re
from fractions import Fraction

from ...models.common.types import (
    normalize_instrument_profile,
)
from .lexer import (
    _is_tempo_token,
    _key_signature_value,
    _parse_tempo_token,
    _time_signature_value,
)
from .notation_types import (
    _contextual_syntax_error,
    _syntax_error,
    _Token,
)
from .score_state import ScoreState, remember_measure_token


def consume_header(state: ScoreState, token: _Token) -> bool:
    """调号、速度和拍号的变化只允许发生在小节起音之前。"""
    raw = token.value
    if (
        state.recovery is not None
        and not state.recovery.playback
        and raw.startswith("instrument=")
    ):
        state.options.instrument_profile = normalize_instrument_profile(
            raw.split("=", 1)[1]
        )
        state.recovery.setting_valid("乐器模式")
        return True
    key_signature = _key_signature_value(raw)
    if key_signature is not None:
        if state.bar.events:
            raise _syntax_error(
                token,
                f"调号 {raw} 必须写在该小节音符之前，不能写在音符后面。"
                "请把调号移到小节开头或紧跟在小节线 | 之后。",
            )
        if state.score.measures and not token.standalone_line:
            remember_measure_token(state, token)
        if state.recovery is not None:
            state.recovery.setting_valid("调号")
        state.current_key = key_signature
        return True
    if _is_tempo_token(raw):
        if state.bar.events:
            raise _syntax_error(
                token,
                f"速度 {raw} 必须写在该小节音符之前，不能写在音符后面。"
                "请把速度移到小节开头或紧跟在小节线 | 之后。",
            )
        if state.score.measures and not token.standalone_line:
            remember_measure_token(state, token)
        state.current_tempo = _parse_tempo_token(token)
        state.tempo_explicit = True
        if state.recovery is not None:
            state.recovery.setting_valid("速度")
        return True
    time_signature = _time_signature_value(raw)
    if time_signature is not None:
        if state.bar.events:
            raise _syntax_error(
                token,
                f"拍号 {raw} 必须写在该小节音符之前，不能写在音符后面。"
                "请把拍号移到小节开头或紧跟在小节线 | 之后。",
            )
        if state.score.measures and not token.standalone_line:
            remember_measure_token(state, token)
        if state.recovery is not None:
            state.recovery.setting_valid("拍号")
        state.current_beats, state.current_beat_type = time_signature
        return True
    if re.fullmatch(r"\d+/\d+", raw):
        raise _syntax_error(token, f"拍号无效：{raw}，分子分母必须为正整数")
    return False


def consume_lane(state: ScoreState, token: _Token) -> bool:
    """声线间独立计时，跨声线的倚音与滑音视为错误。"""
    raw = token.value
    if raw == "&":
        if state.pending.grace:
            raise _contextual_syntax_error(
                state.pending.grace_token, "倚音标记后必须跟随同一声线的主音"
            )
        # 声线分隔：结束当前声线，下一条声线从小节起点重新开始计时。
        if not state.bar.event_lanes:
            raise _syntax_error(
                token,
                "声线分隔符 & 不能出现在小节开头，请先写第 1 声线的内容",
            )
        if state.bar.events_in_current_lane == 0:
            raise _syntax_error(
                token, "声线分隔符 & 不能连续出现，每条声线至少一个事件"
            )
        if state.pending.slide:
            raise _syntax_error(token, "连线滑音 ^lh 不能跨声线连接")
        state.bar.lane += 1
        state.bar.lane_separator_tokens[state.bar.lane] = token
        state.bar.events_in_current_lane = 0
        state.bar.cursor = Fraction(0, 1)
        return True
    return False
