"""确定分谱的原文范围。分页后的页眉属于该页第一个声部，偏移始终基于完整正文。"""

from __future__ import annotations

import json
from bisect import bisect_left, bisect_right
from collections.abc import Iterator
from dataclasses import dataclass
from re import Match

from ...models.common.messages import msg
from ...utils.jianpu_pages import PAGE_MARKER_RE as _PAGE_MARKER_RE
from .notation_types import (
    JianpuSyntaxError,
    _source_token,
)
from .section_markers import (
    _PAGE_MARKER_START_RE,
    _PART_MARKER_RE,
    _PART_MARKER_START_RE,
    _find_page_markers,
    _first_invalid_marker_line,
    _is_config_line,
    _ParsedPageMarker,
    _strip_page_marker_lines,
)


@dataclass(frozen=True, slots=True)
class PartSection:
    name: str
    start: int
    end: int
    page_index: int
    page_input_file_name: str
    header: str


def document_markers(text: str) -> tuple[list[_ParsedPageMarker], list[Match[str]]]:
    page_markers = _find_page_markers(text)
    page_marker_lines = list(_PAGE_MARKER_START_RE.finditer(text))
    if len(page_markers) != len(page_marker_lines):
        raise JianpuSyntaxError(
            _first_invalid_marker_line(text, _PAGE_MARKER_RE, _PAGE_MARKER_START_RE),
            msg("diagnostic.pageQuotes"),
        )
    for i, page_marker in enumerate(page_markers):
        if page_marker.number != i + 1:
            raise JianpuSyntaxError(
                _source_token(text, page_marker.start, page_marker.end),
                msg("diagnostic.pageOrder", expected=i + 1, actual=page_marker.number),
            )

    markers = list(_PART_MARKER_RE.finditer(text))
    marker_lines = list(_PART_MARKER_START_RE.finditer(text))
    if len(markers) != len(marker_lines):
        raise JianpuSyntaxError(
            _first_invalid_marker_line(text, _PART_MARKER_RE, _PART_MARKER_START_RE),
            msg("diagnostic.partQuotes"),
        )

    if markers:
        _check_page_parts(text, page_markers, markers)
    return page_markers, markers


def _check_page_parts(
    text: str, page_markers: list[_ParsedPageMarker], markers: list[Match[str]]
) -> None:
    prefix = text[: markers[0].start()]
    prefix_without_page_markers = _strip_page_marker_lines(prefix)
    if any(
        not _is_config_line(line.strip())
        for line in prefix_without_page_markers.splitlines()
    ):
        raise JianpuSyntaxError(
            _source_token(text, markers[0].start(), markers[0].end()),
            msg("diagnostic.beforePart"),
        )

    # 有分谱的文档要求每页至少一个声部，否则正文会被并入上一页。
    starts = [marker.start() for marker in markers]
    for pm_index, page_marker in enumerate(page_markers):
        next_page_start = (
            page_markers[pm_index + 1].start
            if pm_index + 1 < len(page_markers)
            else len(text)
        )
        part_index = bisect_left(starts, page_marker.end)
        if part_index == len(starts) or starts[part_index] >= next_page_start:
            raise JianpuSyntaxError(
                _source_token(text, page_marker.start, page_marker.end),
                msg("diagnostic.missingPart", page=page_marker.number),
            )


def _part_name(text: str, match: Match[str], i: int, page_part_index: int) -> str:
    marker_number = int(match.group("number"))
    if marker_number != page_part_index:
        raise JianpuSyntaxError(
            _source_token(text, match.start(), match.end()),
            msg(
                "diagnostic.partOrder",
                expected=page_part_index,
                actual=marker_number,
            ),
        )
    try:
        part_name = json.loads(match.group("name"))
    except json.JSONDecodeError as exc:
        raise JianpuSyntaxError(
            _source_token(text, match.start(), match.end()),
            msg("diagnostic.partJson", index=i + 1),
        ) from exc
    if not isinstance(part_name, str):
        raise JianpuSyntaxError(
            _source_token(text, match.start(), match.end()),
            msg("diagnostic.partName", index=i + 1),
        )

    return part_name


def part_sections(
    text: str, page_markers: list[_ParsedPageMarker], markers: list[Match[str]]
) -> Iterator[PartSection]:
    page_starts = [page.start for page in page_markers]
    previous_page = None
    page_part_index = 0
    pending_header_start: int | None = None
    for i, match in enumerate(markers):
        page_offset = bisect_left(page_starts, match.start()) - 1
        page = page_markers[page_offset] if page_offset >= 0 else None
        if page is not previous_page:
            previous_page = page
            page_part_index = 0
        page_part_index += 1
        name = _part_name(text, match, i, page_part_index)
        start = match.end()
        if text[start : start + 2] == "\r\n":
            start += 2
        elif start < len(text) and text[start] in {"\n", "\r"}:
            start += 1

        header = (
            text[page.end if page else 0 : match.start()]
            if page_part_index == 1
            else ""
        )
        if pending_header_start is not None:
            start = min(start, pending_header_start)
            pending_header_start = None
        end = markers[i + 1].start() if i + 1 < len(markers) else len(text)

        next_index = bisect_right(page_starts, start)
        if next_index < len(page_starts) and page_starts[next_index] < end:
            end = page_starts[next_index]
            header_newline = text.find("\n", end)
            pending_header_start = (
                len(text) if header_newline < 0 else header_newline + 1
            )
        yield PartSection(
            name,
            start,
            end,
            page.number - 1 if page else 0,
            page.input_file_name if page else "",
            header,
        )
