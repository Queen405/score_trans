"""确定分谱的原文范围。分页后的页眉属于该页第一个声部，偏移始终基于完整正文。"""

from __future__ import annotations

import json
from bisect import bisect_left
from collections.abc import Iterator
from dataclasses import dataclass
from re import Match

from ....models.common.messages import msg
from ....models.score import JianpuScore
from ....models.syntax.schemas import SyntaxDiagnostic
from ....utils.jianpu_pages import PAGE_MARKER_RE as _PAGE_MARKER_RE
from ...score.voices import split_staff_name
from ..notation_types import (
    JianpuSyntaxError,
    ParsedJianpuPart,
    _source_token,
    _utf16_length,
)
from ..measures.recovery import _PreviewRecovery
from .section_markers import (
    _PAGE_MARKER_START_RE,
    _PART_MARKER_RE,
    _PART_MARKER_START_RE,
    _find_page_markers,
    has_music_body,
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


def document_markers(
    text: str, *, diagnostics: list[SyntaxDiagnostic] | None = None
) -> tuple[list[_ParsedPageMarker], list[Match[str]]]:
    page_markers = _find_page_markers(text)
    page_marker_lines = list(_PAGE_MARKER_START_RE.finditer(text))
    if len(page_markers) != len(page_marker_lines):
        raise JianpuSyntaxError(
            _first_invalid_marker_line(text, _PAGE_MARKER_RE, _PAGE_MARKER_START_RE),
            msg(
                "diagnostic.pageFormat"
                if diagnostics is not None
                else "diagnostic.pageQuotes"
            ),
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
            msg(
                "diagnostic.partFormat"
                if diagnostics is not None
                else "diagnostic.partQuotes"
            ),
        )

    if markers:
        for error in missing_part_errors(text, page_markers, markers):
            if diagnostics is None:
                raise error
            diagnostics.append(error.diagnostic())
        _check_part_prefix(text, markers[0], page_markers)
    return page_markers, markers


def _check_part_prefix(
    text: str, first: Match[str], pages: list[_ParsedPageMarker]
) -> None:
    # 诊断时前面可能有整页识别失败，不能把该页的残缺正文当成下一页的页眉。
    owner = next((p for p in reversed(pages) if p.start < first.start()), None)
    start = owner.end if owner is not None and owner.number > 1 else 0
    prefix = text[start : first.start()]
    prefix_without_page_markers = _strip_page_marker_lines(prefix)
    if any(
        not _is_config_line(line.strip())
        for line in prefix_without_page_markers.splitlines()
    ):
        raise JianpuSyntaxError(
            _source_token(text, first.start(), first.end()),
            msg("diagnostic.beforePart"),
        )


def missing_part_errors(
    text: str, page_markers: list[_ParsedPageMarker], markers: list[Match[str]]
) -> Iterator[JianpuSyntaxError]:
    """严格解析遇错停止，编辑器一次收集所有缺少分谱的页。"""
    starts = [marker.start() for marker in markers]
    for pm_index, page_marker in enumerate(page_markers):
        next_page_start = (
            page_markers[pm_index + 1].start
            if pm_index + 1 < len(page_markers)
            else len(text)
        )
        part_index = bisect_left(starts, page_marker.end)
        if part_index == len(starts) or starts[part_index] >= next_page_start:
            if not has_music_body(text[page_marker.end : next_page_start]):
                continue
            yield JianpuSyntaxError(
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


def _after_line(text: str, end: int) -> int:
    if text.startswith("\r\n", end):
        return end + 2
    return end + int(text.startswith("\n", end))


def part_ranges(
    text: str, page_markers: list[_ParsedPageMarker], markers: list[Match[str]]
) -> Iterator[tuple[int, int, _ParsedPageMarker | None, int]]:
    """按标记原序给出正文起止位置、所属页和页内声部序号，供解析与诊断共用。"""
    page_starts = [page.start for page in page_markers]
    previous_page = None
    ordinal = 0
    for i, match in enumerate(markers):
        page_offset = bisect_left(page_starts, match.start()) - 1
        page = page_markers[page_offset] if page_offset >= 0 else None
        ordinal = ordinal + 1 if page is previous_page else 1
        previous_page = page

        start = _after_line(text, match.end())
        if page is not None and page.number > 1 and ordinal == 1:
            # 识别失败会留下连续的空页，每页首声部只能包含本页的页眉。
            start = _after_line(text, page.end)
        end = markers[i + 1].start() if i + 1 < len(markers) else len(text)
        if page_offset + 1 < len(page_markers):
            end = min(end, page_markers[page_offset + 1].start)
        yield start, end, page, ordinal


def part_sections(
    text: str, page_markers: list[_ParsedPageMarker], markers: list[Match[str]]
) -> Iterator[PartSection]:
    if not markers:
        for i, marker in enumerate(page_markers):
            start = marker.start if i else 0
            end = page_markers[i + 1].start if i + 1 < len(page_markers) else len(text)
            yield PartSection("", start, end, i, marker.input_file_name)
        return
    for i, (start, end, page, ordinal) in enumerate(
        part_ranges(text, page_markers, markers)
    ):
        match = markers[i]
        name = _part_name(text, match, i, ordinal)
        yield PartSection(
            name,
            start,
            end,
            page.number - 1 if page else 0,
            page.input_file_name if page else "",
        )


def assembled_part(
    text: str,
    section: PartSection,
    score: JianpuScore,
    part_index: int,
    recovery: _PreviewRecovery | None,
) -> ParsedJianpuPart:
    start, end = section.start, section.end
    page_index = section.page_index
    base_utf16 = _utf16_length(text[:start])
    _offset_measures(score, base_utf16)

    score.part_index = part_index
    score.part_name, score.part_staff = split_staff_name(section.name)
    score.page_index = page_index
    score.page_input_file_name = section.page_input_file_name
    return ParsedJianpuPart(
        score=score,
        part_index=part_index,
        part_name=section.name,
        body_start_utf16=base_utf16,
        body_end_utf16=base_utf16 + _utf16_length(text[start:end]),
        page_index=page_index,
        page_input_file_name=section.page_input_file_name,
        playback_muted_lanes=recovery.muted_lanes if recovery else {},
    )


def _offset_measures(score: JianpuScore, base_utf16: int) -> None:
    for measure in score.measures:
        if measure.source_start_utf16 is not None:
            measure.source_start_utf16 += base_utf16
        if measure.source_end_utf16 is not None:
            measure.source_end_utf16 += base_utf16
