"""按页和分谱推进文档上下文，分别支持严格解析和可编辑预览。"""

from __future__ import annotations

import json
from dataclasses import replace

from ...models.score import (
    DocumentState,
    JianpuPitch,
    JianpuScore,
)
from ...utils.jianpu_pages import PAGE_MARKER_RE as _PAGE_MARKER_RE
from ..voices import split_staff_name
from .lexer import _read_new_syntax
from .notation_types import (
    JianpuOptions,
    JianpuSyntaxError,
    ParsedJianpuPart,
    ParsedToken,
    _TextPositionIndex,
    _utf16_length,
)
from .part_checks import (
    _assign_measure_number_bases,
    _stitch_cross_page_endings,
    _validate_multi_rest_parts,
    _validate_part_measure_counts,
)
from .recovery import (
    _attach_recovered_syntax_errors,
    _PreviewRecovery,
    _remap_part_syntax_error,
)
from .score_builder import _parse_score_tokens
from .section_markers import (
    _PAGE_MARKER_START_RE,
    _PART_MARKER_RE,
    _PART_MARKER_START_RE,
    _find_page_markers,
    _first_invalid_marker_line,
    _header_title,
    _is_config_line,
    _marker_token,
    _strip_page_marker_lines,
)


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


class _ValidationSession:
    """Private to one validation request; never shares mutable scores across requests."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.positions = _TextPositionIndex(text)
        self._scores: dict[
            tuple[str, str | None, str, int, int, int, bool, bool],
            tuple[JianpuScore, DocumentState],
        ] = {}
        self._original_parts: list[ParsedJianpuPart] | ValueError | None = None
        self._last_text: str | None = None
        self._last_parts: list[ParsedJianpuPart] | ValueError | None = None
        self._counts: dict[str, int | None] = {}

    def parse_score(
        self,
        text: str,
        *,
        title: str | None,
        state: DocumentState,
        close_open_ending: bool = True,
    ) -> JianpuScore:
        key = (
            text,
            title,
            state.key,
            state.beats,
            state.beat_type,
            state.tempo,
            state.tempo_explicit,
            close_open_ending,
        )
        saved = self._scores.get(key)
        if saved is None:
            score = parse_jianpu_score(
                text,
                title=title,
                _document_state=state,
                _close_open_ending=close_open_ending,
            )
            self._scores[key] = (score, replace(state))
        else:
            score, end_state = saved
            state.key = end_state.key
            state.beats = end_state.beats
            state.beat_type = end_state.beat_type
            state.tempo = end_state.tempo
            state.tempo_explicit = end_state.tempo_explicit
        # Only the score and measure metadata are changed by strict part assembly
        # (absolute offsets, page metadata, cross-page endings). Events are read-only
        # in validation, so do not deep-copy the musical event graph on every retry.
        return replace(score, measures=[replace(measure) for measure in score.measures])

    def parts(self, text: str) -> list[ParsedJianpuPart]:
        result = (
            self._original_parts
            if text == self.text
            else (self._last_parts if text == self._last_text else None)
        )
        if result is None:
            try:
                result = parse_jianpu_parts(text, _validation_session=self)
            except JianpuSyntaxError as exc:
                result = JianpuSyntaxError(
                    replace(exc.token), exc.detail, severity=exc.severity
                )
            except ValueError as exc:
                result = ValueError(str(exc))
            if text == self.text:
                self._original_parts = result
            else:
                self._last_text, self._last_parts = text, result
        if isinstance(result, JianpuSyntaxError):
            # The caller may relabel the token with its global measure number.
            raise JianpuSyntaxError(
                replace(result.token), result.detail, severity=result.severity
            )
        if isinstance(result, ValueError):
            raise ValueError(str(result))
        return result

    def estimate_count(self, text: str) -> int | None:
        if text not in self._counts:
            try:
                score = self.parse_score(text, title=None, state=DocumentState())
                self._counts[text] = sum(
                    measure.repeat_count for measure in score.measures
                )
            except Exception:  # noqa: BLE001 — preserve the malformed-part fallback
                self._counts[text] = None
        return self._counts[text]


def parse_jianpu_parts(
    text: str,
    *,
    title: str | None = None,
    recover: bool = False,
    recover_playback: bool = False,
    _document_state: DocumentState | None = None,
    _validation_session: _ValidationSession | None = None,
) -> list[ParsedJianpuPart]:
    """Parse a Jianpu document into parts.

    ``recover=True`` is for rendering: a measure-level syntax error no longer
    aborts the whole document. The broken measure is kept as an empty
    placeholder carrying ``Measure.syntax_error`` so the layout and measure
    Document-structure errors in page/part markers still raise. Measure-local
    notation and lyric errors instead keep a marked placeholder so rendering can
    continue without shifting subsequent measures.

    ``recover_playback=True`` silences only erroneous lanes, refusing structural
    errors rather than guessing global playback settings.

    ``_document_state`` is both the initial state and the final-state output for
    callers that parse one page at a time. Inside a full document, each part
    inherits the latest key, meter and tempo from the previous part.
    """
    if _validation_session is not None and (recover or recover_playback):
        raise ValueError("语法检查缓存仅用于严格解析")
    if recover and recover_playback:
        raise ValueError("渲染与试听容错模式不能同时启用")
    document_state = _document_state or DocumentState()
    text = text.lstrip("\ufeff")
    page_markers = _find_page_markers(text)
    page_marker_lines = list(_PAGE_MARKER_START_RE.finditer(text))
    if len(page_markers) != len(page_marker_lines):
        raise JianpuSyntaxError(
            _first_invalid_marker_line(text, _PAGE_MARKER_RE, _PAGE_MARKER_START_RE),
            '分页标记格式无效，请使用 // @page 1 或 // @page 1 name="文件名"，'
            '名称中的引号需要写成 \\"',
        )
    for i, page_marker in enumerate(page_markers):
        if page_marker.number != i + 1:
            raise JianpuSyntaxError(
                _marker_token(text, page_marker.start, page_marker.end),
                f"分页标记序号不连续：期望 @page {i + 1}，实际 @page {page_marker.number}",
            )

    markers = list(_PART_MARKER_RE.finditer(text))
    marker_lines = list(_PART_MARKER_START_RE.finditer(text))
    if len(markers) != len(marker_lines):
        raise JianpuSyntaxError(
            _first_invalid_marker_line(text, _PART_MARKER_RE, _PART_MARKER_START_RE),
            '分谱标记格式无效，请使用 // @part 1 name="声部名称"，'
            '名称中的引号需要写成 \\"',
        )
    if not markers:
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
    prefix = text[: markers[0].start()]
    prefix_without_page_markers = _strip_page_marker_lines(prefix)
    if any(
        not _is_config_line(line.strip())
        for line in prefix_without_page_markers.splitlines()
    ):
        raise JianpuSyntaxError(
            _marker_token(text, markers[0].start(), markers[0].end()),
            "第一个分谱标记之前不能包含简谱正文",
        )

    # F6：用了 @part 的文档里，每一页都必须有自己的 @part，否则该页正文会被
    # 静默并入上一页最后一个声部、page_index 丢失。完全无 @part 的多页文档
    # （单声部）走上面的「整篇一个 score」分支，不受影响。
    for pm_index, page_marker in enumerate(page_markers):
        next_page_start = (
            page_markers[pm_index + 1].start
            if pm_index + 1 < len(page_markers)
            else len(text)
        )
        if not any(page_marker.end <= m.start() < next_page_start for m in markers):
            raise JianpuSyntaxError(
                _marker_token(text, page_marker.start, page_marker.end),
                f"第 {page_marker.number} 页缺少分谱标记，请在该页 // @page 之后添加 "
                f'// @part 1 name="声部名称"',
            )

    parts: list[ParsedJianpuPart] = []
    page_count = len(page_markers) if page_markers else 1
    current_page_start: int = -1
    page_part_index = 0
    resolved_document_title = title
    # F2：上一个声部正文被 @page 截断时，其后的页眉归属下一个声部（起点前移）。
    # 最后一个声部之后的页眉 v1 暂静默丢弃，F6（v2）改为显式报错。
    pending_header_start: int | None = None
    for i, match in enumerate(markers):
        marker_number = int(match.group("number"))
        preceding_pages = [pm for pm in page_markers if pm.start < match.start()]
        page_start = preceding_pages[-1].start if preceding_pages else -1
        if page_start != current_page_start:
            current_page_start = page_start
            page_part_index = 0
        page_part_index += 1
        if marker_number != page_part_index:
            raise JianpuSyntaxError(
                _marker_token(text, match.start(), match.end()),
                f"分谱标记序号不连续：期望 @part {page_part_index}，实际 @part {marker_number}",
            )
        try:
            part_name = json.loads(match.group("name"))
        except json.JSONDecodeError as exc:
            raise JianpuSyntaxError(
                _marker_token(text, match.start(), match.end()),
                f"第 {i + 1} 个分谱名称不是有效 JSON 字符串",
            ) from exc
        if not isinstance(part_name, str):
            raise JianpuSyntaxError(
                _marker_token(text, match.start(), match.end()),
                f"第 {i + 1} 个分谱名称必须是字符串",
            )
        start = match.end()
        if text[start : start + 2] == "\r\n":
            start += 2
        elif start < len(text) and text[start] in {"\n", "\r"}:
            start += 1
        page_header_title: str | None = None
        if page_part_index == 1 and resolved_document_title is None:
            page_header_start = preceding_pages[-1].end if preceding_pages else 0
            page_header_title = _header_title(text[page_header_start : match.start()])
            if page_header_title:
                resolved_document_title = page_header_title
        # F2：声部正文不得越过下一个 @page 标记——页眉（写在 @page 之后、
        # 本页第一个 @part 之前的调号/拍号等）归属下一页的第一个声部。
        # 实现方式是把下一声部的正文起点前移到页眉起点，而非拼接字符串，
        # 这样 UTF-16 偏移与行号靠 _strip_page_marker_lines 的等长替换自动对齐。
        if pending_header_start is not None:
            start = min(start, pending_header_start)
            pending_header_start = None
        end = markers[i + 1].start() if i + 1 < len(markers) else len(text)
        next_page_start = next(
            (pm.start for pm in page_markers if start < pm.start < end),
            None,
        )
        if next_page_start is not None:
            end = next_page_start
            header_start = next_page_start
            header_newline = text.find("\n", header_start)
            pending_header_start = (
                len(text) if header_newline < 0 else header_newline + 1
            )
        part_text = text[start:end]
        part_text_without_page_markers = _strip_page_marker_lines(part_text)
        recovery = (
            _PreviewRecovery(playback=recover_playback)
            if recover or recover_playback
            else None
        )
        page_index = preceding_pages[-1].number - 1 if preceding_pages else 0
        page_input_file_name = (
            preceding_pages[-1].input_file_name if preceding_pages else ""
        )
        try:
            if _validation_session is not None:
                score = _validation_session.parse_score(
                    part_text_without_page_markers,
                    title=resolved_document_title,
                    state=document_state,
                    close_open_ending=page_index >= page_count - 1,
                )
            else:
                score = parse_jianpu_score(
                    part_text_without_page_markers,
                    title=resolved_document_title,
                    _document_state=document_state,
                    _recovery=recovery,
                    # 页边不是曲终：房子/反复可以续到下一页，留给
                    # _stitch_cross_page_endings 把同号重开的房子折回一栋。
                    _close_open_ending=page_index >= page_count - 1,
                )
        except JianpuSyntaxError as exc:
            raise _remap_part_syntax_error(exc, text, start) from exc
        if recovery is not None:
            _attach_recovered_syntax_errors(score, recovery, text, start)
        if score.title and resolved_document_title is None:
            resolved_document_title = score.title
        base_utf16 = _utf16_length(text[:start])
        for measure in score.measures:
            if measure.source_start_utf16 is not None:
                measure.source_start_utf16 += base_utf16
            if measure.source_end_utf16 is not None:
                measure.source_end_utf16 += base_utf16
        score.part_index = len(parts)
        score.part_name, score.part_staff = split_staff_name(part_name)
        score.page_index = page_index
        score.page_input_file_name = page_input_file_name
        parts.append(
            ParsedJianpuPart(
                score=score,
                part_index=score.part_index,
                part_name=part_name,
                body_start_utf16=_utf16_length(text[:start]),
                body_end_utf16=_utf16_length(text[:end]),
                page_index=page_index,
                page_input_file_name=page_input_file_name,
                playback_muted_lanes=recovery.muted_lanes if recovery else {},
            )
        )

    _stitch_cross_page_endings(parts)
    _validate_multi_rest_parts(text, parts, recover=recover)
    if recover_playback:
        _assign_measure_number_bases(parts)
        _validate_part_measure_counts(text, parts)
    part_count = len(parts)
    for part in parts:
        part.score.part_count = part_count
        part.score.page_count = page_count
    return parts


def parse_jianpu_score(
    text: str,
    *,
    title: str | None = None,
    _document_state: DocumentState | None = None,
    _recovery: _PreviewRecovery | None = None,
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
    return _parse_score_tokens(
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
