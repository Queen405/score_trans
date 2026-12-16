"""单次诊断共用的分谱边界、原文位置与解析缓存。"""

from __future__ import annotations
from copy import deepcopy

from collections.abc import Callable
from dataclasses import replace
from re import Match

from ....models.score import DocumentState, JianpuScore
from ....models.syntax.schemas import SyntaxDiagnostic
from .. import jianpu_text
from ..notation_types import JianpuSyntaxError, ParsedJianpuPart, _TextPositionIndex
from ..document.part_sections import document_markers
from ..document.section_markers import _ParsedPageMarker


class ValidationSession:
    """Private to one validation request; never shares mutable scores across requests."""

    def __init__(self, text: str, checkpoint: Callable[[], None] | None = None) -> None:
        self.text = text
        self.checkpoint = checkpoint or (lambda: None)
        self.positions = _TextPositionIndex(text)
        self._markers: tuple[list[_ParsedPageMarker], list[Match[str]]] | None = None
        self._scores: dict[
            tuple[str, str | None, str, int, int, int, bool, bool],
            tuple[JianpuScore, DocumentState],
        ] = {}
        self._original_parts: list[ParsedJianpuPart] | ValueError | None = None
        self._last_text: str | None = None
        self._last_parts: list[ParsedJianpuPart] | ValueError | None = None
        self._counts: dict[str, int | None] = {}

    def prepare(self) -> list[SyntaxDiagnostic]:
        self.checkpoint()
        issues: list[SyntaxDiagnostic] = []
        self._markers = document_markers(self.text, diagnostics=issues)
        return issues

    def markers_for(
        self, text: str
    ) -> tuple[list[_ParsedPageMarker], list[Match[str]]]:
        # 掩码保留 UTF-16 偏移。非 BMP 错词替换为空格时码点数会增加，需要重新定位。
        if self._markers is not None and len(text) == len(self.text):
            return self._markers
        return document_markers(text, diagnostics=[])

    def parse_score(
        self,
        text: str,
        *,
        title: str | None,
        state: DocumentState,
        close_open_ending: bool = True,
    ) -> JianpuScore:
        self.checkpoint()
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
            score = jianpu_text.parse_jianpu_score(
                text,
                title=title,
                _document_state=state,
                _defer_ranges=True,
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
        if any(
            block.mark_offset is not None
            for m in score.measures
            for block in m.text_blocks
        ):
            return deepcopy(score)
        return replace(score, measures=[replace(measure) for measure in score.measures])

    def parts(self, text: str) -> list[ParsedJianpuPart]:
        self.checkpoint()
        result = (
            self._original_parts
            if text == self.text
            else (self._last_parts if text == self._last_text else None)
        )
        if result is None:
            try:
                result = jianpu_text.parse_jianpu_parts(text, _validation_session=self)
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
