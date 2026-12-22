"""/C: 和弦块的词项与前缀解析。"""

from __future__ import annotations

import re
from fractions import Fraction

from ....models.common.messages import msg
from ...notation.jianpu_tokens import DURATION_PREFIXES, consume_duration_prefix
from ..notation_types import JianpuSyntaxError, _source_token, _Token

_FRAC_TOKEN_RE = re.compile(r"^(?P<length>[0-9]+/[0-9]+)\$(?P<body>.+)\$$")
_BRACE_TOKEN_RE = re.compile(
    r"^(?P<prefix>(?:[whqs]|d{1,5})?)\{(?P<content>[^&{}|\s$]+)\}$"
)
_BAD_BODY_CHARS = "{}&|$"


def _bad_inner(value: str) -> bool:
    return any(ch in _BAD_BODY_CHARS or ch.isspace() for ch in value)


def chord_word(text: str, raw: str, start: int, end: int) -> tuple[Fraction, str]:
    token = _source_token(text, start, end, raw)
    frac = _FRAC_TOKEN_RE.fullmatch(raw)
    if frac:
        try:
            delta = Fraction(frac.group("length"))
        except (ValueError, ZeroDivisionError):
            raise JianpuSyntaxError(token, msg("diagnostic.chordFraction")) from None
        body = frac.group("body")
        if body.startswith("{") and body.endswith("}") and len(body) >= 3:
            inner = body[1:-1]
            if _bad_inner(inner):
                raise JianpuSyntaxError(token, msg("diagnostic.chordBraces"))
            body = inner
        elif _bad_inner(body):
            raise JianpuSyntaxError(token, msg("diagnostic.chordFraction"))
        if delta <= 0:
            raise JianpuSyntaxError(token, msg("diagnostic.chordFraction"))
        return delta, body

    brace = _BRACE_TOKEN_RE.fullmatch(raw)
    if brace:
        prefix = brace.group("prefix")
        delta = DURATION_PREFIXES[prefix] if prefix else Fraction(1)
        return delta, brace.group("content")
    if "{" in raw or "}" in raw:
        raise JianpuSyntaxError(token, msg("diagnostic.chordBraces"))
    if "$" in raw or "&" in raw or "|" in raw:
        raise JianpuSyntaxError(token, msg("diagnostic.chordToken", value=raw))
    delta, body = consume_duration_prefix(raw)
    if not body or delta <= 0:
        raise JianpuSyntaxError(token, msg("diagnostic.chordToken", value=raw))
    return delta, body


def chord_lane(
    text: str, raw: str, offset: int
) -> list[tuple[Fraction, Fraction, str, _Token]]:
    entries: list[tuple[Fraction, Fraction, str, _Token]] = []
    cursor = Fraction(0)
    for match in re.finditer(r"\S+", raw):
        ws = offset + match.start()
        we = ws + len(match.group())
        delta, body = chord_word(text, match.group(), ws, we)
        entries.append(
            (cursor, delta, body, _source_token(text, ws, we, match.group()))
        )
        cursor += delta
    return entries


def split_outside(text: str, sep: str, offset: int) -> list[tuple[str, int]]:
    parts: list[tuple[str, int]] = []
    current = 0
    i = 0
    while i < len(text):
        ch = text[i]
        if ch in "{$":
            close = "}" if ch == "{" else "$"
            j = text.find(close, i + 1)
            if j != -1 and ch not in text[i + 1 : j]:
                i = j + 1
                continue
        elif ch == sep:
            parts.append((text[current:i], offset + current))
            current = i + 1
        i += 1
    parts.append((text[current:], offset + current))
    return parts


def chord_segment(
    text: str, raw: str, offset: int, lane_count: int | None
) -> tuple[list[list[tuple[Fraction, Fraction, str, _Token]]], int]:
    lane_parts = split_outside(raw, "&", offset)
    count = len(lane_parts) if lane_count is None else lane_count
    if len(lane_parts) != count:
        anchor = offset + (len(raw) - len(raw.lstrip()))
        raise JianpuSyntaxError(
            _source_token(text, anchor, anchor + 1, "&"),
            msg("diagnostic.chordLanes"),
        )
    return [
        chord_lane(text, part, part_offset) for part, part_offset in lane_parts
    ], count
