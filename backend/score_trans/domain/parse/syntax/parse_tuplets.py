"""连音组总时值由前缀给出，组内权重决定各事件的准确时值。"""

from __future__ import annotations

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
    normalize_event_marks,
)
from ..notation_types import _syntax_error, _Token, _utf16_length
from .grace_marks import _parse_grace_mark
from .parse_events import (
    _append_unique_mark,
    _consume_tuplet_inline_marks,
    _leading_mark_token,
    _mark_kind_name,
    _match_dynamic_prefix,
    _match_mark_token,
    _parse_event_token,
    _unique_marks,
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
        grace = _parse_grace_mark(part, token, body_offset + part_offset)
        if grace is not None:
            position, pitches = grace
            if position in pending.grace:
                raise _syntax_error(token, msg("diagnostic.graceDuplicate"))
            pending.grace[position] = pitches
            continue
        if part.startswith("^") and _match_mark_token(part[1:]) is None:
            raise _syntax_error(
                token,
                msg("diagnostic.mark", value=_leading_mark_token(part)),
            )
        mark = _tuplet_standalone_mark(part)
        if mark is not None:
            kind, name = mark
            if kind == "dynamic":
                pending.dynamic = name
            elif kind == "ornament":
                _append_unique_mark(pending.ornaments, name)
            elif kind == "technical":
                _append_unique_mark(pending.technical, name)
            elif kind == "spanner":
                pending.slide = True
            else:
                _append_unique_mark(pending.articulations, name)
            continue
        inline_marks, event_part = _consume_tuplet_inline_marks(part)
        if not event_part:
            raise _syntax_error(token, msg("diagnostic.tupletTarget", value=part))
        event_offset_in_part = len(part.rstrip()) - len(event_part)
        event_offset_in_value = body_offset + part_offset + event_offset_in_part

        part_token = _inner_token(token, event_part, event_offset_in_value)
        event = _parse_event_token(part_token)
        event.member_offset = _utf16_length(token.value[:event_offset_in_value])
        if pending.grace:
            if event.kind != "note":
                raise _syntax_error(part_token, msg("diagnostic.graceRest"))
            event.grace_before.extend(pending.grace.get("before", []))
            event.grace_after.extend(pending.grace.get("after", []))
            pending.grace.clear()
        inline_articulations = [
            name for kind, name in inline_marks if kind == "articulation"
        ]
        inline_ornaments = [name for kind, name in inline_marks if kind == "ornament"]
        inline_technical = [name for kind, name in inline_marks if kind == "technical"]
        has_slide = pending.slide or any(
            kind == "spanner" for kind, _name in inline_marks
        )
        inline_dynamic = next(
            (name for kind, name in reversed(inline_marks) if kind == "dynamic"),
            None,
        )
        if inline_dynamic or pending.dynamic:
            event.dynamic = inline_dynamic or pending.dynamic
        event_articulations = list(
            event.articulations or ([event.articulation] if event.articulation else [])
        )
        event_articulations = _unique_marks(
            event_articulations,
            pending.articulations,
            inline_articulations,
        )
        if event_articulations:
            event.articulations = event_articulations
            event.articulation = event_articulations[0]
        event.ornaments = _unique_marks(
            list(event.ornaments),
            pending.ornaments,
            inline_ornaments,
        )
        event.technical = _unique_marks(
            list(event.technical),
            pending.technical,
            inline_technical,
        )
        event.slide_stop = has_slide
        normalize_event_marks(event)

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
