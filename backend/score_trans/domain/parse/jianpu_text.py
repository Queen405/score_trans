"""按页和分谱推进文档上下文，分别支持严格解析和可编辑预览。"""

from __future__ import annotations

from dataclasses import replace

from ...models.score import (
    DocumentState,
    JianpuPitch,
    JianpuScore,
)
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
from .part_sections import PartSection, document_markers, part_sections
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
                    replace(exc.token), exc.localized, severity=exc.severity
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
                replace(result.token), result.localized, severity=result.severity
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


def _parse_section(
    text: str,
    section: PartSection,
    part_index: int,
    page_count: int,
    *,
    title: str | None,
    document_state: DocumentState,
    recovery: _PreviewRecovery | None,
    session: _ValidationSession | None,
) -> ParsedJianpuPart:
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
                _close_open_ending=close_ending,
            )
    except JianpuSyntaxError as exc:
        raise _remap_part_syntax_error(exc, text, start) from exc
    if recovery is not None:
        _attach_recovered_syntax_errors(score, recovery, text, start)
    base_utf16 = _utf16_length(text[:start])
    for measure in score.measures:
        if measure.source_start_utf16 is not None:
            measure.source_start_utf16 += base_utf16
        if measure.source_end_utf16 is not None:
            measure.source_end_utf16 += base_utf16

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
    _validation_session: _ValidationSession | None = None,
) -> list[ParsedJianpuPart]:
    """按文档顺序继承调号、拍号与速度。局部预览错误保留小节，试听只静音错误声部。"""
    if _validation_session is not None and (recover or recover_playback):
        raise ValueError("语法检查缓存仅用于严格解析")
    if recover and recover_playback:
        raise ValueError("渲染与试听容错模式不能同时启用")
    document_state = _document_state or DocumentState()
    text = text.lstrip("\ufeff")

    page_markers, markers = document_markers(text)
    if not markers:
        return _unmarked_part(
            text,
            page_markers,
            title=title,
            document_state=document_state,
            recover=recover,
            recover_playback=recover_playback,
        )

    parts: list[ParsedJianpuPart] = []
    page_count = len(page_markers) or 1
    for section in part_sections(text, page_markers, markers):
        if title is None and section.header:
            title = _header_title(section.header) or None
        recovery = (
            _PreviewRecovery(playback=recover_playback)
            if recover or recover_playback
            else None
        )

        part = _parse_section(
            text,
            section,
            len(parts),
            page_count,
            title=title,
            document_state=document_state,
            recovery=recovery,
            session=_validation_session,
        )
        if part.score.title and title is None:
            title = part.score.title
        parts.append(part)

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
