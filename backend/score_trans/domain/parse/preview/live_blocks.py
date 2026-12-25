"""即时预览中 /L: 与 /C: 尾块的独立容错处理。"""

from __future__ import annotations

from dataclasses import dataclass

from ....models.score import DocumentState, JianpuScore
from ..measures.chords import find_chord_block_end
from ..measures.lyrics import _find_lyric_block_end
from ..measures.recovery import _PreviewRecovery
from ..notation_types import JianpuSyntaxError, _utf16_length
from .live_segment import _candidate, _commit


@dataclass(slots=True)
class _BlockSpan:
    cp_start: int
    cp_end: int
    u16_start: int
    u16_end: int
    closed: bool


def _block_span(text: str, cp: int, *, lyric: bool) -> _BlockSpan:
    end = (
        _find_lyric_block_end(text, cp + 3)
        if lyric
        else find_chord_block_end(text, cp + 3)
    )
    cp_end = len(text) if end is None else end + 1
    return _BlockSpan(
        cp,
        cp_end,
        _utf16_length(text[:cp]),
        _utf16_length(text[:cp_end]),
        end is not None,
    )


def _errors_in_span(recovery: _PreviewRecovery, span: _BlockSpan) -> bool:
    return any(
        err.token.start_utf16 is not None
        and span.u16_start <= err.token.start_utf16 < span.u16_end
        for err in recovery.errors.values()
    )


def _error_in_span(exc: JianpuSyntaxError, span: _BlockSpan | None) -> bool:
    start = exc.token.start_utf16
    return (
        start is not None
        and span is not None
        and span.u16_start <= start < span.u16_end
    )


def _mask_cp_span(text: str, start: int, end: int) -> str:
    return "".join(
        ch if index < start or index >= end or ch in "\r\n" else " "
        for index, ch in enumerate(text)
    )


def parse_tail_blocks_live(
    text: str,
    lyric_cp: int | None,
    chord_cp: int | None,
    document_state: DocumentState,
) -> tuple[JianpuScore, _PreviewRecovery] | None:
    """返回 None 表示无尾块；有尾块时 /L: 独立降级，/C: 按段容错保留有效和弦。"""
    if lyric_cp is None and chord_cp is None:
        return None
    lyric = _block_span(text, lyric_cp, lyric=True) if lyric_cp is not None else None
    chord = _block_span(text, chord_cp, lyric=False) if chord_cp is not None else None

    candidates: list[str] = []
    if (lyric and not lyric.closed) or (chord and not chord.closed):
        candidates.append(text + " /")
    candidates.append(text)

    for candidate in candidates:
        try:
            result = _candidate(candidate, document_state)
        except JianpuSyntaxError as exc:
            if _error_in_span(exc, lyric):
                continue
            if _error_in_span(exc, chord) and chord is not None:
                masked = _mask_cp_span(text, chord.cp_start, chord.cp_end)
                return _commit(document_state, _candidate(masked, document_state))
            raise
        if lyric is None or not _errors_in_span(result[1], lyric):
            return _commit(document_state, result)

    assert lyric is not None
    masked = _mask_cp_span(text, lyric.cp_start, lyric.cp_end)
    return _commit(document_state, _candidate(masked, document_state))
