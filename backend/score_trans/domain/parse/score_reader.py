from __future__ import annotations
from ...models.score import (
    DocumentState,
    JianpuScore,
)
from .document.lexer import _read_new_syntax
from .measures.chords import apply_chords
from .notation_types import (
    ParsedJianpuPart,
    _utf16_length,
)
from .document.page_batch import PageBatch
from .measures.recovery import (
    _PreviewRecovery,
)
from .score_builder import _parse_score_tokens


def parse_jianpu_score(
    text: str,
    *,
    title: str | None = None,
    _document_state: DocumentState | None = None,
    _recovery: _PreviewRecovery | None = None,
    _close_open_ending: bool = True,
) -> JianpuScore:
    normalized = text.lstrip("\ufeff")
    options, token_lines, lyrics, chords = _read_new_syntax(
        normalized, recovery=_recovery
    )
    document_state = _document_state or DocumentState()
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
        initial_key=options.key if options.key_explicit else document_state.key,
        initial_beats=initial_beats,
        initial_beat_type=initial_beat_type,
        recovery=_recovery,
        close_open_ending=_close_open_ending,
        document_state=document_state,
    )
    apply_chords(score, chords, _recovery)

    score.notation_text = normalized
    # 分页解析由外层 PageBatch 统一处理跨页范围。
    if _document_state is None:
        document = PageBatch()
        document.add(
            normalized,
            [ParsedJianpuPart(score, 0, "", 0, _utf16_length(normalized))],
            [],
        )
        document.align(recover=_recovery is not None).finish()
    return score
