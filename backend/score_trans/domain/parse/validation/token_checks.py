from __future__ import annotations
from ...notation.jianpu_tokens import RANGE_TOKEN
import re
from ....models.common.messages import msg
from ...notation.jianpu_tokens import (
    MAX_MULTI_REST_MEASURES,
    TUPLET_OPEN_PATTERN,
    multi_rest_count,
)
from ...notation.performance_marks import (
    mark_for_token,
)
from ..document.lexer import (
    _is_tempo_token,
    _key_signature_value,
    _parse_tempo_token,
    _time_signature_value,
)
from ..notation_types import (
    _ENDING_CLOSE_TOKENS,
    _ENDING_OPEN_PATTERN,
    JianpuSyntaxError,
    _syntax_error,
    _Token,
    _utf16_length,
)
from ..syntax.grace_marks import _parse_grace_mark
from ..syntax.parse_events import (
    _consume_tuplet_inline_marks,
    _match_dynamic_prefix,
    _measure_level_mark,
    _ornament_name,
    _parse_event_token,
)
from ..syntax.parse_tuplets import _is_tuplet_token, _parse_tuplet_token


def _validate_jianpu_token(token: _Token) -> None:
    raw = token.value
    if _is_boundary_sign(token):
        return
    if _structural_token(raw):
        return
    if _validate_declaration(token):
        return
    if raw.startswith("^"):
        _validate_mark(token)
        return
    if _is_tuplet_token(raw):
        _parse_tuplet_token(token)
        return
    if re.match(TUPLET_OPEN_PATTERN, raw):
        raise _syntax_error(token, msg("diagnostic.tupletEnd"))
    _parse_event_token(token)


def _is_structural_syntax_error(error: JianpuSyntaxError) -> bool:
    return (
        error.localized.key.startswith(
            ("diagnostic.tuplet", "diagnostic.chord", "diagnostic.multiRest")
        )
        or error.localized.key == "diagnostic.markChord"
    )


def _is_boundary_sign(token: _Token) -> bool:
    raw = token.value
    if raw.startswith("|*"):
        if not multi_rest_count(raw):
            raise _syntax_error(
                token, msg("diagnostic.multiRestCount", limit=MAX_MULTI_REST_MEASURES)
            )
        return True
    return RANGE_TOKEN.fullmatch(raw) is not None


def _validate_mark(token: _Token) -> None:
    raw = token.value
    name = raw[1:]
    if (
        raw in {"^rl", "^re"}
        or _parse_grace_mark(raw, token) is not None
        or mark_for_token(name) is not None
        or _ornament_name(name) is not None
    ):
        return
    inline_marks, event_part = _consume_tuplet_inline_marks(raw)
    if not inline_marks or not event_part:
        raise _syntax_error(token, msg("diagnostic.mark", value=raw))
    event_offset = raw.find(event_part)
    _parse_event_token(
        _Token(
            value=event_part,
            line=token.line,
            column=token.column + event_offset,
            start_utf16=(token.start_utf16 or 0) + _utf16_length(raw[:event_offset]),
            end_utf16=token.end_utf16,
            measure=token.measure,
        )
    )


def _validate_declaration(token: _Token) -> bool:
    raw = token.value
    measure_mark = _measure_level_mark(raw)
    if raw.startswith("{"):
        raise _syntax_error(
            token,
            msg("diagnostic.endingFormat", value=raw),
        )
    if re.fullmatch(r"\d+/\d+", raw):
        raise _syntax_error(token, msg("diagnostic.meter", value=raw))
    if _is_tempo_token(raw):
        _parse_tempo_token(token)
        return True
    if measure_mark is not None:
        raise _syntax_error(
            token,
            msg("diagnostic.measureMark", value=raw),
        )
    if raw.startswith("\\"):
        if _match_dynamic_prefix(raw[1:]) is None:
            raise _syntax_error(token, msg("diagnostic.dynamic", value=raw))
        return True
    return False


def _structural_token(raw: str) -> bool:
    measure_mark = _measure_level_mark(raw)
    return (
        raw in {"|", "||", "|:", ":|", "&"}
        or re.fullmatch(r"\*\d+", raw)
        or _ENDING_OPEN_PATTERN.fullmatch(raw) is not None
        or raw in _ENDING_CLOSE_TOKENS
        or _key_signature_value(raw) is not None
        or _time_signature_value(raw) is not None
        or (measure_mark is not None and measure_mark[1] is not None)
    )
