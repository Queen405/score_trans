"""按页和分谱推进文档上下文，分别支持严格解析和可编辑预览。"""

from __future__ import annotations

from dataclasses import dataclass
from re import Match
from typing import TYPE_CHECKING

from ...models.score import (
    DocumentState,
    JianpuPitch,
    JianpuScore,
)
from ..voices import split_staff_name
from .diagnostic_ranges import _relabel_part_error_measure
from .lexer import _read_new_syntax
from .notation_types import (
    JianpuOptions,
    JianpuSyntaxError,
    ParsedJianpuPart,
    ParsedToken,
    _utf16_length,
)
from .page_batch import PageBatch
from .part_checks import (
    _assign_measure_number_bases,
    _stitch_cross_page_endings,
    _validate_multi_rest_parts,
    _validate_part_measure_counts,
)
from .part_groups import resolve_part_groups
from .part_sections import PartSection, document_markers, part_sections
from .range_marks import finish_ranges
from .recovery import (
    _attach_recovered_syntax_errors,
    _PreviewRecovery,
    _remap_part_syntax_error,
)
from .score_builder import _parse_score_tokens
from .section_markers import (
    _header_title,
    _ParsedPageMarker,
    _strip_page_marker_lines,
)

if TYPE_CHECKING:
    from .validation_session import ValidationSession


def parse_jianpu(text: str) -> tuple[JianpuOptions, list[ParsedToken]]:
    score = parse_jianpu_score(text)
    options = JianpuOptions(
        key=score.target_key,
        beats=score.beats,
        beat_type=score.beat_type,
        title=score.title,
        tempo=score.tempo,
        instrument_profile=score.instrument_profile,
    )
    tokens: list[ParsedToken] = []
    for measure in score.measures:
        for event in measure.events:
            if event.kind == "rest":
                tokens.append(ParsedToken("rest", "0", event.duration))
            else:
                pitch = event.pitches[0] if event.pitches else JianpuPitch(1)
                tokens.append(
                    ParsedToken(
                        "note",
                        str(pitch.degree),
                        event.duration,
                        pitch.octave,
                        pitch.accidental,
                    )
                )
        tokens.append(ParsedToken("bar", "|"))
    return options, tokens


def parse_jianpu_scores(text: str, *, title: str | None = None) -> list[JianpuScore]:
    return [part.score for part in parse_jianpu_parts(text, title=title)]


def _unmarked_part(
    text: str,
    page_markers: list[_ParsedPageMarker],
    *,
    title: str | None,
    document_state: DocumentState,
    recover: bool,
    recover_playback: bool,
) -> list[ParsedJianpuPart]:
    recovery = (
        _PreviewRecovery(playback=recover_playback)
        if recover or recover_playback
        else None
    )
    score = parse_jianpu_score(
        _strip_page_marker_lines(text),
        title=title,
        _document_state=document_state,
        _recovery=recovery,
        _defer_ranges=True,
    )
    if recovery is not None:
        _attach_recovered_syntax_errors(score, recovery, text, 0)
    if page_markers:
        page = page_markers[0]
        score.page_index = page.number - 1
        score.page_count = len(page_markers)
        score.page_input_file_name = page.input_file_name
    return [
        ParsedJianpuPart(
            score=score,
            part_index=0,
            part_name="",
            body_start_utf16=0,
            body_end_utf16=_utf16_length(text),
            page_index=score.page_index,
            page_input_file_name=score.page_input_file_name,
            playback_muted_lanes=recovery.muted_lanes if recovery else {},
        )
    ]


def _offset_measures(score: JianpuScore, base_utf16: int) -> None:
    for measure in score.measures:
        if measure.source_start_utf16 is not None:
            measure.source_start_utf16 += base_utf16
        if measure.source_end_utf16 is not None:
            measure.source_end_utf16 += base_utf16


def _parse_section(
    text: str,
    section: PartSection,
    parsed: list[ParsedJianpuPart],
    page_count: int,
    *,
    title: str | None,
    document_state: DocumentState,
    recovery: _PreviewRecovery | None,
    session: ValidationSession | None,
) -> ParsedJianpuPart:
    part_index = len(parsed)
    start, end = section.start, section.end
    page_index = section.page_index
    part_text = _strip_page_marker_lines(text[start:end])
    # 连续的反复与跳房子可跨页，最后一页才自动闭合。
    close_ending = page_index >= page_count - 1
    try:
        if session is not None:
            score = session.parse_score(
                part_text,
                title=title,
                state=document_state,
                close_open_ending=close_ending,
            )
        else:
            score = parse_jianpu_score(
                part_text,
                title=title,
                _document_state=document_state,
                _recovery=recovery,
                _defer_ranges=True,
                _close_open_ending=close_ending,
            )
    except JianpuSyntaxError as exc:
        error = _remap_part_syntax_error(exc, text, start)
        if session is not None:
            _relabel_part_error_measure(error.token, parsed, page_index)
        raise error from exc
    if recovery is not None:
        _attach_recovered_syntax_errors(score, recovery, text, start)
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


def parse_jianpu_parts(
    text: str,
    *,
    title: str | None = None,
    recover: bool = False,
    recover_playback: bool = False,
    _document_state: DocumentState | None = None,
    _validation_session: ValidationSession | None = None,
    _batch: PageBatch | None = None,
) -> list[ParsedJianpuPart]:
    """按文档顺序继承调号、拍号与速度。局部预览错误保留小节，试听只静音错误声部。"""
    if _validation_session is not None and (recover or recover_playback):
        raise ValueError("语法检查缓存仅用于严格解析")
    if recover and recover_playback:
        raise ValueError("渲染与试听容错模式不能同时启用")
    context = _ParseContext(
        title,
        _document_state or DocumentState(),
        recover,
        recover_playback,
        _validation_session,
    )
    return _parse_document(text.lstrip("﻿"), context, _batch)


@dataclass(slots=True)
class _ParseContext:
    title: str | None
    state: DocumentState
    recover: bool
    playback: bool
    session: ValidationSession | None


def _parse_document(
    text: str, context: _ParseContext, batch: PageBatch | None
) -> list[ParsedJianpuPart]:
    session = context.session
    pages, markers = session.markers_for(text) if session else document_markers(text)
    if markers:
        parts = _marked_parts(text, pages, markers, context)
    else:
        parts = _unmarked_part(
            text,
            pages,
            title=context.title,
            document_state=context.state,
            recover=context.recover,
            recover_playback=context.playback,
        )
    if batch is not None:
        batch.add(text, parts, markers)
    else:
        recover = context.recover or context.playback
        resolve_part_groups(parts, markers, recover)
        finish_ranges(parts, text, recover)
        _stitch_cross_page_endings(parts)
    if markers:
        _finish_parts(
            text,
            parts,
            len(pages) or 1,
            recover=context.recover,
            recover_playback=context.playback,
        )
    return parts


def _marked_parts(
    text: str,
    page_markers: list[_ParsedPageMarker],
    markers: list[Match[str]],
    context: _ParseContext,
) -> list[ParsedJianpuPart]:
    parts: list[ParsedJianpuPart] = []
    page_count = len(page_markers) or 1
    title = context.title
    for section in part_sections(text, page_markers, markers):
        if title is None and section.header:
            title = _header_title(section.header) or None
        recovery = (
            _PreviewRecovery(playback=context.playback)
            if context.recover or context.playback
            else None
        )

        part = _parse_section(
            text,
            section,
            parts,
            page_count,
            title=title,
            document_state=context.state,
            recovery=recovery,
            session=context.session,
        )
        if part.score.title and title is None:
            title = part.score.title
        parts.append(part)

    return parts


def _finish_parts(
    text: str,
    parts: list[ParsedJianpuPart],
    page_count: int,
    *,
    recover: bool,
    recover_playback: bool,
) -> None:
    """完成页内分谱间校验，保留原始页数。"""
    _validate_multi_rest_parts(text, parts, recover=recover)
    if recover_playback:
        _assign_measure_number_bases(parts)
        _validate_part_measure_counts(text, parts)
    part_count = len(parts)
    for part in parts:
        part.score.part_count = part_count
        part.score.page_count = page_count


def parse_jianpu_score(
    text: str,
    *,
    title: str | None = None,
    _document_state: DocumentState | None = None,
    _recovery: _PreviewRecovery | None = None,
    _defer_ranges: bool = False,
    _close_open_ending: bool = True,
) -> JianpuScore:
    normalized = text.lstrip("\ufeff")
    options, token_lines, lyrics = _read_new_syntax(normalized, recovery=_recovery)
    document_state = _document_state or DocumentState()
    initial_key = options.key if options.key_explicit else document_state.key
    initial_beats = options.beats if options.meter_explicit else document_state.beats
    initial_beat_type = (
        options.beat_type if options.meter_explicit else document_state.beat_type
    )
    score = _parse_score_tokens(
        options,
        token_lines,
        lyrics,
        title=title,
        initial_tempo=document_state.tempo,
        initial_key=initial_key,
        initial_beats=initial_beats,
        initial_beat_type=initial_beat_type,
        recovery=_recovery,
        close_open_ending=_close_open_ending,
        document_state=document_state,
    )

    if not _defer_ranges:
        finish_ranges(
            [ParsedJianpuPart(score, 0, "", 0, _utf16_length(normalized))],
            normalized,
            _recovery is not None,
        )
    return score
