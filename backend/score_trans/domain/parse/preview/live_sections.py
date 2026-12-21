"""保留编辑中的残缺页眉与分谱标记，为光标选区提供稳定坐标。"""

from __future__ import annotations

import json
from dataclasses import dataclass
from re import Match

from ....models.common.messages import msg
from ....utils.jianpu_pages import PAGE_MARKER_RE as _PAGE_MARKER_RE
from ..notation_types import JianpuSyntaxError, _source_token
from ..document.section_markers import (
    _PAGE_MARKER_START_RE,
    _PART_MARKER_RE,
    _PART_MARKER_START_RE,
    has_music_body,
)


@dataclass(slots=True)
class _Segment:
    start: int
    end: int
    page_index: int = 0
    name: str = ""
    error: JianpuSyntaxError | None = None
    marker: Match[str] | None = None


def _segments(text: str) -> list[_Segment]:
    parts = list(_PART_MARKER_START_RE.finditer(text))
    pages = list(_PAGE_MARKER_START_RE.finditer(text))
    if not parts:
        # Preserve the existing single-score semantics for documents without @part.
        return [_Segment(0, len(text))]
    result: list[_Segment] = []
    populated_pages: set[int] = set()
    page_cursor = -1
    previous_page = -1
    for index, marker in enumerate(parts):
        while (
            page_cursor + 1 < len(pages)
            and pages[page_cursor + 1].start() < marker.start()
        ):
            page_cursor += 1
        populated_pages.add(page_cursor)
        start = marker.end()
        end = parts[index + 1].start() if index + 1 < len(parts) else len(text)
        if page_cursor + 1 < len(pages):
            end = min(end, pages[page_cursor + 1].start())
        # Later-page headers belong to that page's first part, as in strict parsing.
        if result and page_cursor != previous_page:
            start = pages[page_cursor].end()
        previous_page = page_cursor
        valid, name, error = _read_header(
            text, marker, pages[page_cursor] if page_cursor >= 0 else None
        )
        result.append(_Segment(start, end, max(0, page_cursor), name, error, valid))
    result.extend(_empty_pages(text, pages, populated_pages))
    return sorted(result, key=lambda segment: segment.start)


def _read_header(
    text: str, marker: Match[str], page: Match[str] | None
) -> tuple[Match[str] | None, str, JianpuSyntaxError | None]:
    valid = _PART_MARKER_RE.fullmatch(text, marker.start(), marker.end())
    error = None
    name = ""
    if valid:
        try:
            name = json.loads(valid.group("name"))
        except json.JSONDecodeError:
            valid = None
    if not valid:
        error = JianpuSyntaxError(
            _source_token(text, marker.start(), marker.end()),
            msg("diagnostic.previewPart"),
        )
    if page is not None and not _PAGE_MARKER_RE.fullmatch(page.group()):
        error = JianpuSyntaxError(
            _source_token(text, page.start(), page.end()),
            msg("diagnostic.previewPage"),
        )
    return valid, name, error


def _empty_pages(
    text: str, pages: list[Match[str]], populated_pages: set[int]
) -> list[_Segment]:
    result = []
    for index, page in enumerate(pages):
        if index in populated_pages:
            continue
        end = pages[index + 1].start() if index + 1 < len(pages) else len(text)
        if not has_music_body(text[page.end() : end]):
            result.append(_Segment(page.end(), end, index))
            continue
        error = JianpuSyntaxError(
            _source_token(text, page.start(), page.end()),
            msg("diagnostic.previewMissingPart"),
        )
        result.append(_Segment(page.end(), end, index, error=error))
    return result
