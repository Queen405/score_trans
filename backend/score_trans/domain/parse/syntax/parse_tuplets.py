"""连音组总时值由前缀给出，组内权重决定各事件的准确时值。"""

from __future__ import annotations

from .tuplet_marks import _remember_mark, _apply_marks
import re
from fractions import Fraction

from ....models.common.messages import msg
from ....models.score import (
    Event,
    TupletSpan,
)
from ...notation.constants import DYNAMICS
from ...notation.jianpu_tokens import (
    DURATION_PREFIXES,
    TUPLET_TOKEN,
    tuplet_ratio,
)
from ...notation.performance_marks import (
    mark_for_token,
)
from ..notation_types import _syntax_error, _Token, _utf16_length
from .grace_marks import _parse_grace_mark
from .parse_events import (
    _consume_tuplet_inline_marks,
    _leading_mark_token,
    _mark_kind_name,
    _match_dynamic_prefix,
    _match_mark_token,
    _parse_event_token,
)
from ..score_state import PendingMarks


def _is_tuplet_token(value: str) -> bool:
    return TUPLET_TOKEN.fullmatch(value.strip()) is not None


def _inner_token(token: _Token, event_part: str, offset: int) -> _Token:
    start = (
        token.start_utf16 + _utf16_length(token.value[:offset])
        if token.start_utf16 is not None
        else None
    )
    return _Token(
        event_part,
        token.line,
        token.column + offset,
        start_utf16=start,
        end_utf16=start + _utf16_length(event_part) if start is not None else None,
        measure=token.measure,
    )


def _group_events(
    token: _Token, body: str, body_offset: int
) -> list[tuple[Event, str]]:
    if "&" in body:
        raise _syntax_error(token, msg("diagnostic.tupletLane"))
    parts = _split_tuplet_body(body)

    pending = PendingMarks()
    parsed: list[tuple[Event, str]] = []
    search_from = 0
    for part in parts:
        part_offset = body.find(part, search_from)
        if part_offset < 0:
            part_offset = search_from
        search_from = part_offset + len(part)
        if _pending_mark(pending, token, part, body_offset + part_offset):
            continue
        event, event_part = _parse_member(
            token, pending, part, body_offset + part_offset
        )

        pending = PendingMarks()
        parsed.append((event, event_part))
    if pending.grace:
        raise _syntax_error(token, msg("diagnostic.graceTarget"))
    if not parsed:
        raise _syntax_error(token, msg("diagnostic.tupletEmpty"))
    if any(event.measure_rest for event, _ in parsed):
        raise _syntax_error(token, msg("diagnostic.tupletRest"))

    return parsed


def _parse_tuplet_token(token: _Token) -> list[tuple[Event, str]]:
    raw_value = token.value
    match = TUPLET_TOKEN.fullmatch(raw_value.strip())
    assert match is not None
    group_length = match["length"]
    inner = match["body"]
    total = _group_duration(token, group_length)

    # 组内记号沿用外层词元在完整文本中的偏移。
    body_offset = (
        (len(raw_value) - len(raw_value.lstrip()))
        + match.start("body")
        + (len(inner) - len(inner.lstrip()))
    )
    body = inner.strip()

    parsed = _group_events(token, body, body_offset)
    if len(parsed) == 1:
        event = parsed[0][0]
        event.duration = total
        event.dotted = 0
        event.slur_start |= bool(match["slur_start"])
        event.slur_stop |= bool(match["slur_stop"])
        return parsed
    _scale_members(token, parsed, total)
    if match["slur_start"]:
        parsed[0][0].slur_start = True
    if match["slur_stop"]:
        parsed[-1][0].slur_stop = True
    return parsed


def _split_tuplet_body(body: str) -> list[str]:
    if not body:
        return []
    if re.search(r"\s", body):
        return [part for part in body.split() if part]
    parts: list[str] = []
    index = 0
    while index < len(body):
        start = index
        index = _consume_tuplet_mark_prefix(body, index)
        match = re.match(
            _COMPACT_TUPLET_EVENT_PATTERN,
            body[index:],
        )
        if match is None or not match.group(0):
            return [body]
        index += match.end()
        parts.append(body[start:index])
    return parts


_COMPACT_PITCH_PATTERN = (
    r"(?:tqf|tqs|qf|qs|bb|x|n|♮|#|b)?"
    r"[1-7][',]*(?:bb|x|#|b)?"
)


_COMPACT_NOTE_OR_REST_PATTERN = (
    r"(?:tqf|tqs|qf|qs|bb|x|n|♮|#|b)?"
    r"[0-7][',]*(?:bb|x|#|b)?"
)


_COMPACT_CHORD_PATTERN = (
    rf"\[{_COMPACT_PITCH_PATTERN}"
    rf"(?:\+{_COMPACT_PITCH_PATTERN})+\]"
)


_COMPACT_TUPLET_EVENT_PATTERN = (
    rf"\(?~?(?:[whqs]|d+)?"
    rf"(?:{_COMPACT_CHORD_PATTERN}|{_COMPACT_NOTE_OR_REST_PATTERN})"
    r"\.*-*\)?~?"
)


def _consume_tuplet_mark_prefix(body: str, index: int) -> int:
    while index < len(body):
        if body.startswith("^", index) and index + 1 < len(body):
            token = _match_mark_token(body[index + 1 :])
            if token:
                index += len(token) + 1
                continue
        if body.startswith("\\", index):
            dynamic = _match_dynamic_prefix(body[index + 1 :])
            if dynamic:
                index += len(dynamic) + 1
                continue
        break
    return index


def _tuplet_standalone_mark(part: str) -> tuple[str, str] | None:
    if part.startswith("\\"):
        dynamic = part[1:]
        if dynamic in DYNAMICS:
            return "dynamic", dynamic
        return None
    if part.startswith("^"):
        raw = part[1:]
        if mark_for_token(raw):
            return _mark_kind_name(raw)
    return None


def _pending_mark(pending: PendingMarks, token: _Token, part: str, offset: int) -> bool:
    grace = _parse_grace_mark(part, token, offset)
    if grace is not None:
        position, pitches = grace
        if position in pending.grace:
            raise _syntax_error(token, msg("diagnostic.graceDuplicate"))
        pending.grace[position] = pitches
        return True
    if part.startswith("^") and _match_mark_token(part[1:]) is None:
        raise _syntax_error(
            token,
            msg("diagnostic.mark", value=_leading_mark_token(part)),
        )
    mark = _tuplet_standalone_mark(part)
    if mark is not None:
        _remember_mark(pending, mark)
        return True
    return False


def _parse_member(
    token: _Token, pending: PendingMarks, part: str, offset: int
) -> tuple[Event, str]:
    inline_marks, event_part = _consume_tuplet_inline_marks(part)
    if not event_part:
        raise _syntax_error(token, msg("diagnostic.tupletTarget", value=part))
    event_offset_in_part = len(part.rstrip()) - len(event_part)
    event_offset_in_value = offset + event_offset_in_part

    part_token = _inner_token(token, event_part, event_offset_in_value)
    event = _parse_event_token(part_token)
    event.member_offset = _utf16_length(token.value[:event_offset_in_value])
    if pending.grace:
        if event.kind != "note":
            raise _syntax_error(part_token, msg("diagnostic.graceRest"))
        event.grace_before.extend(pending.grace.get("before", []))
        event.grace_after.extend(pending.grace.get("after", []))
        pending.grace.clear()
    _apply_marks(event, pending, inline_marks)
    return event, event_part


def _group_duration(token: _Token, group_length: str | None) -> Fraction:
    try:
        if group_length is None:
            total = Fraction(1)
        elif group_length in DURATION_PREFIXES:
            total = DURATION_PREFIXES[group_length]
        else:
            total = Fraction(group_length)
    except (ValueError, ZeroDivisionError):
        raise _syntax_error(token, msg("diagnostic.tupletFraction")) from None
    if total <= 0:
        raise _syntax_error(token, msg("diagnostic.tupletDuration"))
    return total


def _scale_members(
    token: _Token, parsed: list[tuple[Event, str]], total: Fraction
) -> None:
    weights = [event.duration for event, _ in parsed]
    actual_count, normal_count = tuplet_ratio(weights, total)
    scale = total / sum(weights)
    group_id = f"{token.line}:{token.column}"

    for index, (event, _) in enumerate(parsed):
        event.duration *= scale
        event.tuplet_id = group_id
        event.tuplet_count = actual_count
        event.tuplet_normal_count = normal_count
        event.tuplet_index = index
        event.tuplet_start = index == 0
        event.tuplet_stop = index == len(parsed) - 1
        event.tuplet_spans = [
            TupletSpan(
                id=group_id,
                start=event.tuplet_start,
                stop=event.tuplet_stop,
            )
        ]
