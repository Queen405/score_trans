"""按词元位置区分小节记号、待决记号与附在音符上的行内记号。"""

from __future__ import annotations
from ..jianpu_tokens import RANGE_TOKEN

from ...models.common.messages import msg
from ..constants import DYNAMICS
from ..range_marks import boundary
from ..performance_marks import (
    mark_for_token,
)
from .append_event import append_event
from .notation_types import (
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
)
from .score_state import ScoreState, remember_measure_token


def consume_dynamic(state: ScoreState, token: _Token) -> bool:
    """区分小节级演奏记号、独立力度及紧跟音符的力度。"""
    raw = token.value
    if match := RANGE_TOKEN.fullmatch(raw):
        remember_measure_token(state, token)
        block = boundary(match["sign"], state.bar.cursor, match["side"], state.bar.lane)
        block.mark_offset = token.start_utf16
        state.bar.blocks.append(block)
        return True
    measure_mark = _measure_level_mark(raw)
    if measure_mark is not None:
        remember_measure_token(state, token)
        kind, mark = measure_mark
        if not mark:
            raise _syntax_error(
                token,
                msg("diagnostic.measureMark", value=raw),
            )
        if state.bar.events:
            raise _syntax_error(
                token,
                msg("diagnostic.measureMarkPosition", value=raw),
            )
        if kind == "ornament":
            _append_unique_mark(state.bar.measure_ornaments, mark)
        else:
            _append_unique_mark(state.bar.measure_articulations, mark)
        return True
    if raw.startswith("\\"):
        remember_measure_token(state, token)
        dynamic = raw[1:]
        if dynamic not in DYNAMICS:
            inline_marks, event_part = _consume_tuplet_inline_marks(raw)
            if not inline_marks or not event_part:
                raise _syntax_error(
                    token,
                    msg("diagnostic.dynamic", value=raw),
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
            append_event(state, event, raw, token)
            return True
        state.pending.dynamic = dynamic
        return True
    return False


def consume_mark(state: ScoreState, token: _Token) -> bool:
    """倚音与装饰音等待宿主，带前缀的音符则在本词元内直接写入。"""
    raw = token.value
    if raw.startswith("^zy"):
        raise _syntax_error(
            token,
            msg("diagnostic.graceLegacy"),
        )
    if raw in {"^rl", "^re"}:
        remember_measure_token(state, token)
        if raw == "^rl":
            state.pending.trill_start = True
        else:
            state.pending.trill_stop = True
        state.pending.trill_token = token
        return True
    grace = _parse_grace_mark(raw, token)
    if grace is not None:
        remember_measure_token(state, token)
        position, pitches = grace
        if position in state.pending.grace:
            raise _syntax_error(token, msg("diagnostic.graceDuplicate"))
        state.pending.grace[position] = pitches
        state.pending.grace_token = token
        return True
    if raw.startswith("^"):
        remember_measure_token(state, token)
        name = raw[1:]
        if mark_for_token(name) is None and _ornament_name(name) is None:
            inline_marks, event_part = _consume_tuplet_inline_marks(raw)
            if not inline_marks or not event_part:
                raise _syntax_error(token, msg("diagnostic.mark", value=raw))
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
            append_event(state, event, raw, token)
            return True
        kind, mark = _mark_kind_name(name)
        if kind == "spanner":
            state.pending.slide = True
            state.pending.slide_token = token
            return True
        if kind == "ornament":
            state.pending.ornaments.append(mark)
        elif kind == "technical":
            state.pending.technical.append(mark)
        else:
            state.pending.articulations.append(mark)
        return True
    return False
