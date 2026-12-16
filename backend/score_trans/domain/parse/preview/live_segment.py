from __future__ import annotations
from ....models.score import DocumentState, JianpuScore
from ..document.lexer import _read_new_syntax
from ..notation_types import (
    JianpuSyntaxError,
)
from ..measures.recovery import _PreviewRecovery
from ..score_builder import _parse_score_tokens


def _candidate(
    candidate: str, document_state: DocumentState
) -> tuple[JianpuScore, _PreviewRecovery, DocumentState]:
    recovery = _PreviewRecovery()
    next_state = DocumentState(tempo_explicit=document_state.tempo_explicit)
    options, tokens, lyrics = _read_new_syntax(candidate, recovery=recovery)
    score = _parse_score_tokens(
        options,
        tokens,
        lyrics,
        title="",
        initial_tempo=document_state.tempo,
        initial_key=options.key if options.key_explicit else document_state.key,
        initial_beats=options.beats if options.meter_explicit else document_state.beats,
        initial_beat_type=options.beat_type
        if options.meter_explicit
        else document_state.beat_type,
        recovery=recovery,
        document_state=next_state,
    )
    return score, recovery, next_state


def _commit(
    document_state: DocumentState,
    result: tuple[JianpuScore, _PreviewRecovery, DocumentState],
) -> tuple[JianpuScore, _PreviewRecovery]:
    score, recovery, next_state = result
    document_state.key = next_state.key
    document_state.beats = next_state.beats
    document_state.beat_type = next_state.beat_type
    document_state.tempo = next_state.tempo
    document_state.tempo_explicit = next_state.tempo_explicit
    document_state.divisions = next_state.divisions
    return score, recovery


def _lyric_errors(
    block_rel_utf16: int, recovery: _PreviewRecovery
) -> list[JianpuSyntaxError]:
    return [
        error
        for error in recovery.errors.values()
        if error.token.start_utf16 is not None
        and error.token.start_utf16 >= block_rel_utf16
    ]
