"""普通小节线、反复、跳房子和多小节休止的边界语义。"""

from __future__ import annotations

import re
from dataclasses import replace

from ....models.common.messages import msg
from ...notation.endings import normalize_ending_number
from ...notation.jianpu_tokens import (
    MAX_MULTI_REST_MEASURES,
    multi_rest_count,
)
from .finish_measure import flush_measure
from ..notation_types import (
    _ENDING_CLOSE_TOKENS,
    _ENDING_DISCONTINUE_TOKEN,
    _ENDING_OPEN_PATTERN,
    _syntax_error,
    _Token,
)
from .recovery import (
    _normalize_parsed_measure,
)
from ..score_state import ScoreState, remember_measure_token


def consume_multi_rest(state: ScoreState, token: _Token) -> bool:
    """一段多小节休止展开为逐小节事件，只有第一小节保留合并数量。"""
    raw = token.value
    if raw.startswith("|*"):
        count = multi_rest_count(raw)
        if not count:
            raise _syntax_error(
                token,
                msg("diagnostic.multiRestCount", limit=MAX_MULTI_REST_MEASURES),
            )
        if (
            not state.bar.events
            or any(
                event.source_token != "w0"
                or not event.measure_rest
                or event.dynamic
                or event.articulations
                or event.ornaments
                or event.technical
                or event.grace_before
                or event.grace_after
                for event in state.bar.events
            )
            or state.bar.blocks
            or state.repeat.repeat_count != 1
            or state.repeat.next_repeat_start
            or state.repeat.ending_start
            or state.repeat.open_ending
            or state.bar.measure_articulations
            or state.bar.measure_ornaments
            or state.pending.slide
            or state.pending.grace
            or state.pending.trill_start
            or state.pending.trill_stop
            or state.pending.dynamic
            or state.pending.articulations
            or state.pending.ornaments
            or state.pending.technical
        ):
            raise _syntax_error(token, msg("diagnostic.multiRestFormat"))
        flush_measure(state, boundary_token=token)
        first_rest = state.score.measures[-1]
        first_rest.multi_rest_count = count
        for _ in range(count - 1):
            continuation = replace(
                first_rest,
                source_number=str(state.bar.measure_number),
                display_number=state.bar.measure_number,
                events=[replace(event) for event in first_rest.events],
                beats=[],
                text_blocks=[],
                validation_errors=[],
                tempo_declared=False,
                multi_rest_count=1,
            )
            _normalize_parsed_measure(continuation)
            if state.recovery is not None:
                state.recovery.profiles[len(state.score.measures)] = (
                    state.options.instrument_profile
                )
            state.score.measures.append(continuation)
            state.bar.measure_number += 1
        state.repeat.last_multi_rest_end = len(state.score.measures)
        return True
    return False


def consume_barline(state: ScoreState, token: _Token, token_index: int) -> bool:
    """普通小节线与前后反复在不同的边界结算。"""
    raw = token.value
    if raw in {"|", "||"}:
        flush_measure(
            state,
            preserve_empty=not state.repeat.skip_empty_bar_after_repeat_end,
            boundary_token=token,
        )
        state.repeat.skip_empty_bar_after_repeat_end = False
        if raw == "||":
            # 双小节线是房子的自动闭合点之一，同时结束当前反复组编号作用域。
            if state.score.measures:
                state.score.measures[-1].section_end = True
            if state.repeat.open_ending is not None and state.score.measures:
                state.score.measures[-1].ending_stop = state.repeat.open_ending
                state.repeat.open_ending = None
                state.repeat.auto_closed_ending_index = token_index
            state.repeat.used_ending_numbers.clear()
        return True
    if raw == "|:":
        flush_measure(state, boundary_token=token)
        state.repeat.next_repeat_start = True
        state.repeat.used_ending_numbers.clear()
        if state.recovery is not None and state.repeat.open_ending is not None:
            # 嵌套反复（房子内出现新的 |:）：播放只能线性展开。
            # warning 延迟到 |: 引入的小节落位时写入，避免被
            # flush_measure 的 warnings 覆盖清掉。
            state.repeat.nested_repeat_token = token
        remember_measure_token(state, token)
        return True
    if raw == ":|":
        flush_measure(state, boundary_token=token)
        if (
            state.score.measures
            and len(state.score.measures) == state.repeat.last_multi_rest_end
        ):
            raise _syntax_error(token, msg("diagnostic.multiRestEnd"))
        if state.score.measures:
            state.score.measures[-1].repeat_end = True
            if state.repeat.open_ending is not None:
                # :| 是 1 房子的典型闭合点；注意 repeat_end 的既有语义
                # 允许附着在更早的小节上（空小节被吞并），房子闭合同理。
                state.score.measures[-1].ending_stop = state.repeat.open_ending
                state.repeat.open_ending = None
                state.repeat.auto_closed_ending_index = token_index
        state.repeat.skip_empty_bar_after_repeat_end = True
        return True
    if re.fullmatch(r"\*\d+", raw):
        repeat_count = max(1, int(raw[1:]))
        if (
            not state.bar.events
            and not state.bar.blocks
            and state.score.measures
            and not state.repeat.next_repeat_start
        ):
            if len(state.score.measures) == state.repeat.last_multi_rest_end:
                raise _syntax_error(token, msg("diagnostic.multiRestRepeat"))
            previous = state.score.measures[-1]
            previous.repeat_count = repeat_count
            if token.end_utf16 is not None and (
                previous.source_end_utf16 is None
                or token.end_utf16 > previous.source_end_utf16
            ):
                previous.source_end_utf16 = token.end_utf16
            state.repeat.repeat_applied_backward = True
        else:
            remember_measure_token(state, token)
            state.repeat.repeat_count = repeat_count
        return True
    return False


def consume_ending(state: ScoreState, token: _Token, token_index: int) -> bool:
    """房子编号作用于当前反复组，显式结束标记作用于上一小节。"""
    raw = token.value
    ending_open = _ENDING_OPEN_PATTERN.fullmatch(raw)
    if ending_open is not None:
        if state.bar.events or state.bar.blocks:
            raise _syntax_error(
                token,
                msg("diagnostic.endingPosition", value=raw),
            )
        if state.repeat.ending_start is not None:
            raise _syntax_error(
                token,
                msg("diagnostic.endingAdjacent", value=raw),
            )
        number = normalize_ending_number(ending_open.group(1))
        previous = state.score.measures[-1] if state.score.measures else None
        continues_after_repeat = (
            previous is not None
            and previous.repeat_end
            and (previous.ending_stop or previous.ending_discontinue) == number
        )
        if number in state.repeat.used_ending_numbers and not continues_after_repeat:
            raise _syntax_error(
                token,
                msg(
                    "diagnostic.endingDuplicate",
                    number=number.replace(",", ", "),
                ),
            )
        if state.repeat.open_ending is not None and state.score.measures:
            # 自动闭合：下一栋房子出现时，前房子在前一小节结束。
            state.score.measures[-1].ending_stop = state.repeat.open_ending
            state.repeat.open_ending = None
        remember_measure_token(state, token)
        state.repeat.ending_start = number
        state.repeat.ending_token = token
        state.repeat.used_ending_numbers.add(number)
        return True
    if raw in _ENDING_CLOSE_TOKENS:
        if (
            state.bar.events
            or state.bar.blocks
            or state.repeat.ending_start is not None
        ):
            raise _syntax_error(
                token,
                msg("diagnostic.endingClose", value=raw),
            )
        previous = state.score.measures[-1] if state.score.measures else None
        number = state.repeat.open_ending
        if (
            raw == _ENDING_DISCONTINUE_TOKEN
            and previous is not None
            and state.repeat.auto_closed_ending_index == token_index - 1
        ):
            number = previous.ending_stop
        if number is None or previous is None:
            raise _syntax_error(token, msg("diagnostic.endingNotOpen", value=raw))
        if raw == _ENDING_DISCONTINUE_TOKEN:
            previous.ending_stop = None
            previous.ending_discontinue = number
        else:
            previous.ending_stop = number
        state.repeat.open_ending = None
        state.repeat.used_ending_numbers.clear()
        remember_measure_token(state, token)
        return True
    if raw.startswith("{"):
        raise _syntax_error(
            token,
            msg("diagnostic.endingFormat", value=raw),
        )
    return False
