"""/C: 和弦块的词项与前缀解析。"""

from __future__ import annotations

import re
from fractions import Fraction

from ....models.common.messages import msg
from ...notation.jianpu_tokens import DURATION_PREFIXES, consume_duration_prefix
from ..notation_types import JianpuSyntaxError, _source_token, _Token

_FRAC_TOKEN_RE = re.compile(r"^(?P<length>[0-9]+/[0-9]+)\$(?P<body>.+)\$$")
_BRACE_TOKEN_RE = re.compile(
    r"^(?P<prefix>(?:[whqs]|d{1,5})?)\{(?P<content>[^{}\n]+)\}$"
)
_FRAC_BRACE_RE = re.compile(r"^\{([^{}\n]+)\}$")
_INLINE_GROUP_RE = re.compile(r"\{[^{}\r\n]*\}|\$[^$\r\n]*\$")
_BAD_BARE_CHARS = "{}&|$"


def _bad_bare(value: str) -> bool:
    return any(ch in _BAD_BARE_CHARS or ch.isspace() for ch in value)


def _mask_group(match: re.Match[str]) -> str:
    raw = match.group(0)
    return raw[0] + ("x" * (len(raw) - 2)) + raw[-1]


def mask_inline_groups(text: str) -> str:
    """把同行闭合的 {...} 与 $...$ 内部字符等长替换为 x（保留外层符号与换行）。"""
    return _INLINE_GROUP_RE.sub(_mask_group, text)


def chord_token_spans(raw: str) -> list[tuple[int, int]]:
    """返回 {label} 或 $...$ 内部空白不被切断的词项区间。"""
    return [(m.start(), m.end()) for m in re.finditer(r"\S+", mask_inline_groups(raw))]


def _parse_frac_word(frac: re.Match[str], token: _Token) -> tuple[Fraction, str]:
    try:
        delta = Fraction(frac.group("length"))
    except (ValueError, ZeroDivisionError):
        raise JianpuSyntaxError(token, msg("diagnostic.chordFraction")) from None
    body = frac.group("body")
    braced = _FRAC_BRACE_RE.fullmatch(body)
    if braced:
        inner = braced.group(1).strip()
        if not inner:
            raise JianpuSyntaxError(token, msg("diagnostic.chordBraces"))
    elif "{" in body or "}" in body:
        raise JianpuSyntaxError(token, msg("diagnostic.chordBraces"))
    else:
        if _bad_bare(body):
            raise JianpuSyntaxError(token, msg("diagnostic.chordFraction"))
        inner = body
    if delta <= 0:
        raise JianpuSyntaxError(token, msg("diagnostic.chordFraction"))
    return delta, inner


def chord_word(text: str, raw: str, start: int, end: int) -> tuple[Fraction, str]:
    token = _source_token(text, start, end, raw)
    frac = _FRAC_TOKEN_RE.fullmatch(raw)
    if frac:
        return _parse_frac_word(frac, token)
    brace = _BRACE_TOKEN_RE.fullmatch(raw)
    if brace and brace.group("content").strip():
        prefix = brace.group("prefix")
        delta = DURATION_PREFIXES[prefix] if prefix else Fraction(1)
        return delta, brace.group("content").strip()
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
    for start, end in chord_token_spans(raw):
        raw_token = raw[start:end]
        ws = offset + start
        we = offset + end
        delta, body = chord_word(text, raw_token, ws, we)
        entries.append((cursor, delta, body, _source_token(text, ws, we, raw_token)))
        cursor += delta
    return entries


def split_outside(text: str, sep: str, offset: int) -> list[tuple[str, int]]:
    masked = mask_inline_groups(text)
    parts: list[tuple[str, int]] = []
    current = 0
    for i, ch in enumerate(masked):
        if ch == sep:
            parts.append((text[current:i], offset + current))
            current = i + 1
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
