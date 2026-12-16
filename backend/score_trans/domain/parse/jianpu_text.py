"""按页和分谱推进文档上下文，分别支持严格解析和可编辑预览。"""

from __future__ import annotations

from .score_reader import parse_jianpu_score as parse_jianpu_score
from .score_tokens import score_tokens
from .notation_types import JianpuOptions, ParsedToken
from dataclasses import dataclass
from re import Match
from typing import TYPE_CHECKING

from ...models.score import (
    DocumentState,
    JianpuScore,
)
from .validation.diagnostic_ranges import _relabel_part_error_measure
from .notation_types import (
    JianpuSyntaxError,
    ParsedJianpuPart,
    _utf16_length,
)
from .document.page_batch import PageBatch
from .document.part_checks import (
    _assign_measure_number_bases,
    _validate_multi_rest_parts,
    _validate_part_measure_counts,
)
from .document.part_groups import read_part_group
from .document.part_sections import (
    PartSection,
    assembled_part,
    document_markers,
    part_sections,
)
from .measures.recovery import (
    _attach_recovered_syntax_errors,
    _PreviewRecovery,
    _remap_part_syntax_error,
)
from .document.section_markers import (
    _header_title,
    has_music_body,
    _ParsedPageMarker,
    _strip_page_marker_lines,
)

if TYPE_CHECKING:
    from .validation.validation_session import ValidationSession


def parse_jianpu(text: str) -> tuple[JianpuOptions, list[ParsedToken]]:
    return score_tokens(parse_jianpu_score(text))


def parse_jianpu_scores(text: str, *, title: str | None = None) -> list[JianpuScore]:
    return [part.score for part in parse_jianpu_parts(text, title=title)]


def _unmarked_part(
    text: str,
    context: _ParseContext,
) -> list[ParsedJianpuPart]:
    recovery = context.recovery()
    score = parse_jianpu_score(
        _strip_page_marker_lines(text),
        title=context.title,
        _document_state=context.state,
        _recovery=recovery,
    )
    if recovery is not None:
        _attach_recovered_syntax_errors(score, recovery, text, 0)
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


def _parse_section(
    text: str,
    section: PartSection,
    parsed: list[ParsedJianpuPart],
    context: _ParseContext,
    page_count: int,
) -> ParsedJianpuPart:
    recovery = context.recovery()
    session = context.session
    document_state = context.state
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
                title=context.title,
                state=document_state,
                close_open_ending=close_ending,
            )
        else:
            score = parse_jianpu_score(
                part_text,
                title=context.title,
                _document_state=document_state,
                _recovery=recovery,
                _close_open_ending=close_ending,
            )
    except JianpuSyntaxError as exc:
        error = _remap_part_syntax_error(exc, text, start)
        if session is not None:
            _relabel_part_error_measure(error.token, parsed, page_index)
        raise error from exc
    if recovery is not None:
        _attach_recovered_syntax_errors(score, recovery, text, start)
    return assembled_part(text, section, score, part_index, recovery)


def parse_jianpu_parts(
    text: str,
    *,
    title: str | None = None,
    recover: bool = False,
    recover_playback: bool = False,
    _document_state: DocumentState | None = None,
    _validation_session: ValidationSession | None = None,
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
    return _parse_document(text.lstrip("﻿"), context, None)


@dataclass(slots=True)
class _ParseContext:
    title: str | None
    state: DocumentState
    recover: bool
    playback: bool
    session: ValidationSession | None

    def recovery(self) -> _PreviewRecovery | None:
        if self.recover or self.playback:
            return _PreviewRecovery(playback=self.playback)
        return None


def parse_jianpu_page(
    text: str, batch: PageBatch, *, title: str | None, recover: bool
) -> list[ParsedJianpuPart]:
    context = _ParseContext(title, batch.state, recover, False, None)
    return _parse_document(text.lstrip("﻿"), context, batch)


def _parse_document(
    text: str, context: _ParseContext, batch: PageBatch | None
) -> list[ParsedJianpuPart]:
    session = context.session
    pages, markers = session.markers_for(text) if session else document_markers(text)
    if markers or pages:
        parts = _document_sections(text, pages, markers, context)
    else:
        parts = _unmarked_part(text, context)
    document = batch or PageBatch()
    parts = _register_parts(document, text, parts, markers, pages)
    if batch is None:
        document.align(recover=context.recover or context.playback).finish()
    if markers or pages:
        _finish_parts(
            text,
            parts,
            len(pages) or 1,
            recover=context.recover,
            recover_playback=context.playback,
        )
    return parts


def _read_page_header(text: str, start: int, end: int, context: _ParseContext) -> None:
    prefix = text[start:end]
    if has_music_body(prefix):
        return
    if context.title is None:
        context.title = _header_title(prefix) or None
    if any(
        line.strip() and not line.strip().startswith("//")
        for line in prefix.splitlines()
    ):
        try:
            parse_jianpu_score(
                prefix,
                _document_state=context.state,
                _recovery=context.recovery(),
            )
        except JianpuSyntaxError as exc:
            raise _remap_part_syntax_error(exc, text, start) from exc


def _document_sections(
    text: str,
    page_markers: list[_ParsedPageMarker],
    markers: list[Match[str]],
    context: _ParseContext,
) -> list[ParsedJianpuPart]:
    parts: list[ParsedJianpuPart] = []
    page_count = len(page_markers) or 1
    previous_end = 0
    for section in part_sections(text, page_markers, markers):
        _read_page_header(text, previous_end, section.start, context)
        previous_end = section.end
        part = _parse_section(text, section, parts, context, page_count)
        if markers and not part.score.measures:
            read_part_group(
                part, markers[part.part_index], context.recover or context.playback
            )
        if part.score.title and context.title is None:
            context.title = part.score.title
        parts.append(part)
    _read_page_header(text, previous_end, len(text), context)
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


def _register_parts(
    document: PageBatch,
    text: str,
    parts: list[ParsedJianpuPart],
    markers: list[Match[str]],
    pages: list[_ParsedPageMarker],
) -> list[ParsedJianpuPart]:
    parts = [part for part in parts if part.score.measures]
    active = [markers[part.part_index] for part in parts] if markers else []
    if pages and parts:
        parts[0].score.source_page_names = tuple(page.input_file_name for page in pages)
    document.add(text, parts, active)
    return parts
