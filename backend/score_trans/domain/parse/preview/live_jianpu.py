"""Source-preserving, measure-local parsing for the editor preview only."""

from __future__ import annotations

import re
from .live_segment import _candidate, _commit
from .live_blocks import parse_tail_blocks_live
from bisect import bisect_right
from dataclasses import replace

from ....models.common.messages import msg
from ....models.render.live import LiveMeasureSelection
from ....models.score import DocumentState, JianpuScore
from ....models.syntax.schemas import SyntaxDiagnostic
from ....utils.jianpu_pages import PAGE_MARKER_RE as _PAGE_MARKER_RE
from ...score.voices import split_staff_name
from .live_measure import preview_measure_index, preview_measures
from .live_sections import _Segment, _segments
from ..measures.chords import _CHORD_LINE_RE
from ..measures.lyrics import _LYRIC_BLOCK_START
from ..notation_types import (
    JianpuSyntaxError,
    ParsedJianpuPart,
    _source_token,
    _TextPositionIndex,
    _utf16_length,
)
from ..document.page_batch import PageBatch
from ..document.part_checks import _assign_measure_number_bases
from ..measures.recovery import _PreviewRecovery, _remap_part_syntax_error
from ..document.section_markers import (
    _PAGE_MARKER_START_RE,
    _strip_page_marker_lines,
)


def _remap_warning(
    warning: SyntaxDiagnostic, positions: _TextPositionIndex, base: int
) -> SyntaxDiagnostic:
    start = base + warning.start
    end = base + warning.end
    line, column = positions.line_column(start)
    return warning.model_copy(
        update={
            "start": start,
            "end": end,
            "line": line,
            "column": column,
            "id": f"{warning.id}-{base}",
        }
    )


def _parse_live_segment(
    stripped_body: str,
    block_rel_cp: int | None,
    document_state: DocumentState,
) -> tuple[JianpuScore, _PreviewRecovery]:
    """解析一个即时预览段；歌词块独立降级，/C: 按小节段容错并保留有效和弦。"""
    chord_match = _CHORD_LINE_RE.search(stripped_body)
    chord_rel_cp = chord_match.start() if chord_match else None
    live = parse_tail_blocks_live(
        stripped_body, block_rel_cp, chord_rel_cp, document_state
    )
    if live is not None:
        return live
    return _commit(document_state, _candidate(stripped_body, document_state))


def _offset_score(score: JianpuScore, base: int) -> None:
    for measure in score.measures:
        for item in (measure, *measure.events):
            if item.source_start_utf16 is not None:
                item.source_start_utf16 += base
            if item.source_end_utf16 is not None:
                item.source_end_utf16 += base


def _read_body(
    body: str, inherited: DocumentState
) -> tuple[JianpuScore, _PreviewRecovery]:
    seed_tempo = inherited.tempo
    lyric = _LYRIC_BLOCK_START.search(body)
    score, recovery = _parse_live_segment(
        _strip_page_marker_lines(body),
        lyric.start() if lyric else None,
        document_state=inherited,
    )
    if score.tempo is None and inherited.tempo_explicit:
        score.tempo = seed_tempo
    return score, recovery


def _preview_headers(
    positions: _TextPositionIndex, segments: list[_Segment]
) -> list[ParsedJianpuPart]:
    parts = []
    for index, segment in enumerate(segments):
        name, staff = split_staff_name(segment.name)
        score = JianpuScore(
            part_name=name,
            part_staff=staff,
            part_index=index,
            page_index=segment.page_index,
        )
        parts.append(
            ParsedJianpuPart(
                score,
                index,
                segment.name,
                positions.offsets[segment.start],
                positions.offsets[segment.end],
                page_index=segment.page_index,
            )
        )
    return parts


def _pending_signs(
    score: JianpuScore, pending: set[tuple[int, str | None]], allow_start: bool
) -> None:
    for measure in score.measures:
        for block in measure.text_blocks:
            if block.mark_offset is None:
                continue
            key = block.direction_lane, block.direction_kind
            if block.text.endswith("!"):
                pending.discard(key)
            elif allow_start:
                pending.add(key)


def _read_preview_part(
    source: str, part: ParsedJianpuPart, state: DocumentState
) -> _PreviewRecovery:
    score, recovery = _read_body(source, state)
    _offset_score(score, part.body_start_utf16)
    header = part.score
    score.part_name, score.part_staff = header.part_name, header.part_staff
    score.part_group = header.part_group
    score.part_index, score.page_index = header.part_index, header.page_index
    part.score = score
    return recovery


def _preview_context(
    source: str, positions: _TextPositionIndex, segments: list[_Segment], selected: int
) -> tuple[list[ParsedJianpuPart], _PreviewRecovery]:
    parts = _preview_headers(positions, segments)
    document = PageBatch()
    document.add(source, parts, [s.marker for s in segments])
    tracks = document.align(recover=True)
    pending: set[tuple[int, str | None]] = set()
    state = DocumentState()
    target_recovery = _PreviewRecovery()
    for index, segment in enumerate(segments):
        if index > selected and not pending:
            break
        if index > selected and segment.error:
            continue
        part = parts[index]
        recovery = _read_preview_part(source[segment.start : segment.end], part, state)
        if index == selected:
            target_recovery = recovery
        if tracks.keys[index] == tracks.keys[selected]:
            _pending_signs(part.score, pending, index <= selected)
    tracks.finish()
    return parts, target_recovery


def _cursor_block_header_end(
    lyric_start: re.Match[str] | None,
    chord_start: re.Match[str] | None,
    cursor_cp: int,
) -> int | None:
    ends = [
        marker.end()
        for marker in (lyric_start, chord_start)
        if marker and cursor_cp >= marker.end()
    ]
    return max(ends, default=None)


def select_live_measure(
    text: str, cursor_offset: int, *, initial_measure_number: int = 1
) -> LiveMeasureSelection:
    # Mask BOM, rather than removing it, so every offset remains in editor coordinates.
    source = (" " + text[1:]) if text.startswith("\ufeff") else text
    cursor = max(0, min(cursor_offset, _utf16_length(source)))
    positions = _TextPositionIndex(source)
    cursor_cp = positions.codepoint(cursor)
    _check_page(source, cursor_cp)
    segments = _segments(source)
    # 后面的分谱不参与当前页的拍号、调号、速度继承及小节编号。
    selected = max(0, bisect_right(segments, cursor_cp, key=lambda s: s.start) - 1)
    target = segments[selected]
    if target.error:
        raise target.error
    parts, recovery = _preview_context(source, positions, segments, selected)
    part = parts[selected]
    _assign_measure_number_bases(parts, initial_measure_number=initial_measure_number)
    if not part.score.measures:
        return LiveMeasureSelection(
            score=part.score, initial_measure_number=part.measure_number_base
        )
    lyric_start = _LYRIC_BLOCK_START.search(source, target.start, target.end)
    chord_start = _CHORD_LINE_RE.search(source, target.start, target.end)
    block_header_end = _cursor_block_header_end(lyric_start, chord_start, cursor_cp)
    lyric_index = (
        source[block_header_end:cursor_cp].count("|")
        if block_header_end is not None
        else None
    )
    measure_index = preview_measure_index(part.score.measures, cursor, lyric_index)
    if measure_index in recovery.errors:
        raise _remap_part_syntax_error(
            recovery.errors[measure_index], source, target.start
        )
    return _selection(part, measure_index, positions, recovery)


def _check_page(source: str, cursor_cp: int) -> None:
    page_before_cursor = None
    for marker in _PAGE_MARKER_START_RE.finditer(source):
        if marker.start() > cursor_cp:
            break
        page_before_cursor = marker
    if page_before_cursor is not None and not _PAGE_MARKER_RE.fullmatch(
        page_before_cursor.group()
    ):
        raise JianpuSyntaxError(
            _source_token(source, page_before_cursor.start(), page_before_cursor.end()),
            msg("diagnostic.previewPage"),
        )


def _selection(
    part: ParsedJianpuPart,
    measure_index: int,
    positions: _TextPositionIndex,
    recovery: _PreviewRecovery,
) -> LiveMeasureSelection:
    number = part.measure_number_base + sum(
        m.repeat_count for m in part.score.measures[:measure_index]
    )
    return LiveMeasureSelection(
        score=replace(
            part.score,
            title="",
            measures=preview_measures(part.score.measures, measure_index),
            instrument_profile=recovery.profiles.get(
                measure_index, part.score.instrument_profile
            ),
        ),
        initial_measure_number=number,
        warnings=([part.group_error] if part.group_error else [])
        + [
            _remap_warning(w, positions, part.body_start_utf16)
            for w in recovery.warnings.get(measure_index, [])
        ],
    )


def _mask_verse(stripped_body: str, block_rel_cp: int) -> str:
    masked = "".join(
        char if char in "\r\n" or index < block_rel_cp else " "
        for index, char in enumerate(stripped_body)
    )
    return masked
