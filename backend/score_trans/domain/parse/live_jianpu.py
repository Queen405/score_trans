"""Source-preserving, measure-local parsing for the editor preview only."""

from __future__ import annotations

import json
from bisect import bisect_right
from dataclasses import dataclass, replace
from re import Match

from ...models.common.messages import msg
from ...models.render.live import LiveMeasureSelection
from ...models.score import DEFAULT_TEMPO, DocumentState, JianpuScore
from ...models.syntax.schemas import SyntaxDiagnostic
from ...utils.jianpu_pages import PAGE_MARKER_RE as _PAGE_MARKER_RE
from ..part_alignment import TrackKey, score_page_keys
from ..voices import split_staff_name
from .lexer import _read_new_syntax
from .live_measure import preview_measure_index, preview_measures
from .lyrics import _LYRIC_BLOCK_START, _find_lyric_block_end
from .notation_types import (
    JianpuSyntaxError,
    ParsedJianpuPart,
    _source_token,
    _TextPositionIndex,
    _utf16_length,
)
from .part_checks import _assign_measure_number_bases, _iter_page_part_groups
from .part_groups import resolve_part_groups
from .range_marks import finish_ranges
from .recovery import _PreviewRecovery, _remap_part_syntax_error
from .score_builder import _parse_score_tokens
from .section_markers import (
    _PAGE_MARKER_START_RE,
    _PART_MARKER_RE,
    _PART_MARKER_START_RE,
    _strip_page_marker_lines,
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
        if page_cursor >= 0 and not _PAGE_MARKER_RE.fullmatch(
            pages[page_cursor].group()
        ):
            page = pages[page_cursor]
            error = JianpuSyntaxError(
                _source_token(text, page.start(), page.end()),
                msg("diagnostic.previewPage"),
            )
        result.append(_Segment(start, end, max(0, page_cursor), name, error, valid))
    for index, page in enumerate(pages):
        if index in populated_pages:
            continue
        end = pages[index + 1].start() if index + 1 < len(pages) else len(text)
        error = JianpuSyntaxError(
            _source_token(text, page.start(), page.end()),
            msg("diagnostic.previewMissingPart"),
        )
        result.append(_Segment(page.end(), end, index, error=error))
    return sorted(result, key=lambda segment: segment.start)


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
    *,
    initial_key: str = "C",
    initial_beats: int = 4,
    initial_beat_type: int = 4,
    initial_tempo: int = DEFAULT_TEMPO,
    document_state: DocumentState | None = None,
) -> tuple[JianpuScore, _PreviewRecovery]:
    """解析一个 segment；歌词块错误时容错降级，保证编辑歌词时预览不中断。

    两级降级：块未闭合先虚拟补结束符（正在输入的歌词仍可附着到音符）；
    其余歌词错误（内容/`&` 流/溢出谱面等，token 偏移落在块内）则把块起到
    段尾掩码为空格（保留换行），无歌词重解析。歌词块之外的错误照常上抛。

    ``initial_*`` 让逐页/逐声部解析的 segment 继承上一段的最新状态；显式
    页眉声明仍然优先。
    """

    def _parse(candidate: str) -> tuple[JianpuScore, _PreviewRecovery, DocumentState]:
        recovery = _PreviewRecovery()
        next_state = DocumentState(
            tempo_explicit=document_state.tempo_explicit if document_state else False
        )
        options, tokens, lyrics = _read_new_syntax(candidate, recovery=recovery)
        score = _parse_score_tokens(
            options,
            tokens,
            lyrics,
            title="",
            initial_tempo=initial_tempo,
            initial_key=options.key if options.key_explicit else initial_key,
            initial_beats=options.beats if options.meter_explicit else initial_beats,
            initial_beat_type=options.beat_type
            if options.meter_explicit
            else initial_beat_type,
            recovery=recovery,
            document_state=next_state,
        )
        return score, recovery, next_state

    def _commit(
        result: tuple[JianpuScore, _PreviewRecovery, DocumentState],
    ) -> tuple[JianpuScore, _PreviewRecovery]:
        score, recovery, next_state = result
        if document_state is not None:
            document_state.key = next_state.key
            document_state.beats = next_state.beats
            document_state.beat_type = next_state.beat_type
            document_state.tempo = next_state.tempo
            document_state.tempo_explicit = next_state.tempo_explicit
            document_state.divisions = next_state.divisions
        return score, recovery

    if block_rel_cp is None:
        return _commit(_parse(stripped_body))
    block_rel_utf16 = _utf16_length(stripped_body[:block_rel_cp])

    def _lyric_errors(recovery: _PreviewRecovery) -> list[JianpuSyntaxError]:
        return [
            error
            for error in recovery.errors.values()
            if error.token.start_utf16 is not None
            and error.token.start_utf16 >= block_rel_utf16
        ]

    candidates = [stripped_body]
    if _find_lyric_block_end(stripped_body, block_rel_cp + 3) is None:
        candidates.insert(0, stripped_body + " /")
    for candidate in candidates:
        try:
            result = _parse(candidate)
            recovery = result[1]
        except JianpuSyntaxError as exc:
            start = exc.token.start_utf16
            if start is None or start < block_rel_utf16:
                raise
            continue
        # The lenient parser records lyric errors instead of raising; the
        # preview still degrades the whole block so typing in lyrics never
        # blocks the surrounding score.
        if not _lyric_errors(recovery):
            return _commit(result)
    masked = "".join(
        char if char in "\r\n" or index < block_rel_cp else " "
        for index, char in enumerate(stripped_body)
    )
    return _commit(_parse(masked))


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
        initial_key=inherited.key,
        initial_beats=inherited.beats,
        initial_beat_type=inherited.beat_type,
        initial_tempo=inherited.tempo,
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


def _preview_track_keys(
    source: str, parts: list[ParsedJianpuPart], segments: list[_Segment]
) -> list[TrackKey]:
    """输入中的残缺标记没有合法声明，其他声部仍按原始位置校验。"""
    valid_parts = []
    markers = []
    for part, segment in zip(parts, segments, strict=True):
        if segment.marker is not None:
            valid_parts.append(part)
            markers.append(segment.marker)
    resolve_part_groups(valid_parts, markers, True)
    pages = [[p.score for p in page] for _, page in _iter_page_part_groups(parts)]
    return [key for row in score_page_keys(pages) for key in row]


def _preview_context(
    source: str, positions: _TextPositionIndex, segments: list[_Segment], selected: int
) -> tuple[list[ParsedJianpuPart], _PreviewRecovery]:
    parts = _preview_headers(positions, segments)
    keys = _preview_track_keys(source, parts, segments)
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
        if keys[index] == keys[selected]:
            _pending_signs(part.score, pending, index <= selected)
    finish_ranges(parts, source, True)
    return parts, target_recovery


def select_live_measure(
    text: str, cursor_offset: int, *, initial_measure_number: int = 1
) -> LiveMeasureSelection:
    # Mask BOM, rather than removing it, so every offset remains in editor coordinates.
    source = (" " + text[1:]) if text.startswith("\ufeff") else text
    cursor = max(0, min(cursor_offset, _utf16_length(source)))
    positions = _TextPositionIndex(source)
    cursor_cp = positions.codepoint(cursor)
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
    lyric_index = (
        source[lyric_start.end() : cursor_cp].count("|")
        if lyric_start and cursor_cp >= lyric_start.end()
        else None
    )
    measure_index = preview_measure_index(part.score.measures, cursor, lyric_index)
    if measure_index in recovery.errors:
        raise _remap_part_syntax_error(
            recovery.errors[measure_index], source, target.start
        )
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
