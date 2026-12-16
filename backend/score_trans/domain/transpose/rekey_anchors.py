"""将移调前后的记号区间转换为编辑器需要的 UTF-16 偏移。"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ...models.jianpu.types import RekeyAnchorMapping
from ..notation.jianpu_tokens import (
    MULTI_REST_BAR,
)
from .rekey_keys import _find_key_tokens
from .rekey_pitch import (
    _BARLINES,
    _TOKEN,
    _detect_newline,
    _is_lyric_or_text_line,
    _is_metadata_line,
    _normalize_newlines,
    _strip_inline_comment,
    _token_pitch_spans,
)


@dataclass(slots=True, frozen=True)
class _CharSpanMapping:
    role: str
    old_start: int
    old_end: int
    new_start: int
    new_end: int


_PitchEntry = tuple[int, int, str, list[tuple[int, int]]]


def _build_rekey_mappings(
    input_normalized: str,
    output_normalized: str,
) -> list[_CharSpanMapping] | None:
    """Build semantic spans from the rekey input text to the rewritten text.

    The governing-key path guarantees that non-key content is one-to-one.  We
    use that invariant here to pair pitch cores without duplicating the parser
    in the frontend.  Offsets are Python character offsets until the final
    UTF-16 conversion in :func:`_to_utf16_mappings`.
    """
    input_lines = input_normalized.split("\n")
    output_lines = output_normalized.split("\n")
    if len(input_lines) != len(output_lines):
        return None

    mappings: list[_CharSpanMapping] = []
    old_line_offset = 0
    new_line_offset = 0
    for input_line, output_line in zip(input_lines, output_lines):
        if input_line != output_line:
            if not _line_mappings(
                mappings, input_line, output_line, old_line_offset, new_line_offset
            ):
                return None
        old_line_offset += len(input_line) + 1
        new_line_offset += len(output_line) + 1
    return mappings


def _line_pitch_entries(
    line: str,
) -> list[tuple[int, int, str, list[tuple[int, int]]]]:
    """Return pitch-bearing tokens, excluding key/metadata/comment tokens."""
    code = _strip_inline_comment(line)
    if "/L:" in code:
        return []
    if _is_lyric_or_text_line(code):
        return []
    key_ranges = _key_ranges(line, code)
    if key_ranges is None:
        return []

    return _pitch_entries(code, key_ranges)


def _append_role_mapping(
    mappings: list[_CharSpanMapping],
    role: str,
    old: tuple[str, int],
    new: tuple[str, int],
) -> None:
    old_core, old_start = old
    new_core, new_start = new
    accidental = role == "accidental"
    old_span = _core_role_span(old_core, accidental=accidental)
    new_span = _core_role_span(new_core, accidental=accidental)
    if old_span is None or new_span is None:
        return
    mappings.append(
        _CharSpanMapping(
            role,
            old_start + old_span[0],
            old_start + old_span[1],
            new_start + new_span[0],
            new_start + new_span[1],
        )
    )


def _core_role_span(core: str, *, accidental: bool) -> tuple[int, int] | None:
    degree = re.search(r"[1-7]", core)
    if degree is None:
        return None
    if not accidental:
        return degree.span()
    return _accidental_span(core) or degree.span()


def _accidental_span(token: str) -> tuple[int, int] | None:
    degree = re.search(r"[1-7]", token)
    if degree is None:
        return None
    if degree.start() > 0:
        return (0, degree.start())
    suffix = re.search(r"(?:bb|x|#|b)$", token)
    return suffix.span() if suffix else None


def _to_utf16_mappings(
    mappings: list[_CharSpanMapping],
    input_text: str,
    output_text: str,
) -> list[RekeyAnchorMapping]:
    return [
        RekeyAnchorMapping(
            role=mapping.role,
            old_start_utf16=_normalized_utf16_offset(input_text, mapping.old_start),
            old_end_utf16=_normalized_utf16_offset(input_text, mapping.old_end),
            new_start_utf16=_normalized_utf16_offset(output_text, mapping.new_start),
            new_end_utf16=_normalized_utf16_offset(output_text, mapping.new_end),
        )
        for mapping in mappings
    ]


def _normalized_utf16_offset(text: str, offset: int) -> int:
    normalized_prefix = _normalize_newlines(text)[:offset]
    expanded_prefix = normalized_prefix.replace("\n", _detect_newline(text))
    return _utf16_length(expanded_prefix)


def _utf16_length(value: str) -> int:
    return len(value.encode("utf-16-le")) // 2


def _core_mappings(
    mappings: list[_CharSpanMapping],
    old_entry: _PitchEntry,
    new_entry: _PitchEntry,
    old_line_offset: int,
    new_line_offset: int,
) -> None:
    old_start, _, old_token, old_spans = old_entry
    new_start, _, new_token, new_spans = new_entry
    for (old_core_start, old_core_end), (
        new_core_start,
        new_core_end,
    ) in zip(old_spans, new_spans):
        old_core = old_token[old_core_start:old_core_end]
        new_core = new_token[new_core_start:new_core_end]
        if old_core == new_core:
            continue
        old_core_start += old_line_offset + old_start
        old_core_end += old_line_offset + old_start
        new_core_start += new_line_offset + new_start
        new_core_end += new_line_offset + new_start
        mappings.append(
            _CharSpanMapping(
                "pitch",
                old_core_start,
                old_core_end,
                new_core_start,
                new_core_end,
            )
        )
        for role in ("note", "accidental"):
            _append_role_mapping(
                mappings, role, (old_core, old_core_start), (new_core, new_core_start)
            )


def _token_mappings(
    mappings: list[_CharSpanMapping],
    old_entry: _PitchEntry,
    new_entry: _PitchEntry,
    old_line_offset: int,
    new_line_offset: int,
) -> bool:
    old_start, old_end, old_token, old_spans = old_entry
    new_start, new_end, new_token, new_spans = new_entry
    if old_token != new_token:
        mappings.append(
            _CharSpanMapping(
                "token",
                old_line_offset + old_start,
                old_line_offset + old_end,
                new_line_offset + new_start,
                new_line_offset + new_end,
            )
        )
    if len(old_spans) != len(new_spans):
        return False
    _core_mappings(mappings, old_entry, new_entry, old_line_offset, new_line_offset)
    return True


def _key_ranges(line: str, code: str) -> list[tuple[int, int]] | None:
    key_ranges = [(token.start, token.end) for token in _find_key_tokens(line)]
    masked = code
    for start, end in reversed(key_ranges):
        masked = masked[:start] + masked[end:]
    if _is_metadata_line(masked):
        return None
    return key_ranges


def _line_mappings(
    mappings: list[_CharSpanMapping],
    input_line: str,
    output_line: str,
    old_line_offset: int,
    new_line_offset: int,
) -> bool:
    old_entries = _line_pitch_entries(input_line)
    new_entries = _line_pitch_entries(output_line)
    if len(old_entries) != len(new_entries):
        return False
    for old_entry, new_entry in zip(old_entries, new_entries):
        if not _token_mappings(
            mappings, old_entry, new_entry, old_line_offset, new_line_offset
        ):
            return False
    return True


def _pitch_entries(code: str, key_ranges: list[tuple[int, int]]) -> list[_PitchEntry]:
    entries: list[tuple[int, int, str, list[tuple[int, int]]]] = []
    for match in _TOKEN.finditer(code):
        start, end = match.span()
        if any(
            start < key_end and end > key_start for key_start, key_end in key_ranges
        ):
            continue
        token = match.group(0)
        if token in _BARLINES or MULTI_REST_BAR.fullmatch(token):
            continue
        spans = _token_pitch_spans(token)
        if spans:
            entries.append((start, end, token, spans))
    return entries
