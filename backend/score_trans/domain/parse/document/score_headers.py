"""调拍、速度及声线切换。新声线从小节起拍重新计时。"""

from __future__ import annotations

import re
from fractions import Fraction

from ....models.common.messages import msg
from ....models.common.types import (
    normalize_instrument_profile,
)
from .lexer import (
    _is_tempo_token,
    _key_signature_value,
    _parse_tempo_token,
    _time_signature_value,
)
from ..measures.mute_lane import mute_playback_lane
from ..notation_types import (
    JianpuSyntaxError,
    _contextual_syntax_error,
    _syntax_error,
    _Token,
)
from ..score_state import ScoreState, remember_measure_token


def _recover_separator(state: ScoreState, error: JianpuSyntaxError) -> None:
    if state.recovery is None or not state.recovery.playback:
        raise error
    if state.recovery.errors:
        raise error
    state.recovery.failed(len(state.score.measures), error, local=True)
    mute_playback_lane(state, state.bar.lane)


def _in_preview(state: ScoreState) -> bool:
    return state.recovery is not None and not state.recovery.playback


def consume_header(state: ScoreState, token: _Token) -> bool:
    """调号、速度和拍号的变化只允许发生在小节起音之前。"""
    raw = token.value
    if _in_preview(state) and raw.startswith("instrument="):
        state.options.instrument_profile = normalize_instrument_profile(
            raw.split("=", 1)[1]
        )
        state.recovery.setting_valid("instrument")
        return True
    key_signature = _key_signature_value(raw)
    if key_signature is not None:
        _check_header_position(state, token, "diagnostic.keyPosition")
        if state.recovery is not None:
            state.recovery.setting_valid("key")
        state.current_key = key_signature
        return True
    if _is_tempo_token(raw):
        _check_header_position(state, token, "diagnostic.tempoPosition")
        state.current_tempo = _parse_tempo_token(token)
        state.tempo_explicit = True
        if state.recovery is not None:
            state.recovery.setting_valid("tempo")
        return True
    time_signature = _time_signature_value(raw)
    if time_signature is not None:
        _check_header_position(state, token, "diagnostic.meterPosition")
        if state.recovery is not None:
            state.recovery.setting_valid("meter")
        state.current_beats, state.current_beat_type = time_signature
        return True
    if re.fullmatch(r"\d+/\d+", raw):
        raise _syntax_error(token, msg("diagnostic.meter", value=raw))
    return False


def consume_lane(state: ScoreState, token: _Token) -> bool:
    """声线间独立计时，跨声线的倚音与滑音视为错误。"""
    raw = token.value
    if raw == "&":
        if state.pending.grace:
            error = _contextual_syntax_error(
                state.pending.grace_token, msg("diagnostic.graceVoice")
            )
            _recover_separator(state, error)
        # 声线分隔：结束当前声线，下一条声线从小节起点重新开始计时。
        if not state.bar.event_lanes:
            _recover_separator(state, _syntax_error(token, msg("diagnostic.laneFirst")))
        if state.bar.events_in_current_lane == 0:
            _recover_separator(
                state, _syntax_error(token, msg("diagnostic.laneRepeated"))
            )
        if state.pending.slide:
            raise _syntax_error(token, msg("diagnostic.slideVoice"))
        state.bar.lane += 1
        state.bar.lane_separator_tokens[state.bar.lane] = token
        state.bar.events_in_current_lane = 0
        state.bar.cursor = Fraction(0, 1)
        return True
    return False


def _check_header_position(state: ScoreState, token: _Token, diagnostic: str) -> None:
    if state.bar.events:
        raise _syntax_error(token, msg(diagnostic, value=token.value))
    if state.score.measures and not token.standalone_line:
        remember_measure_token(state, token)
