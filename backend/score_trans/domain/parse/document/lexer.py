"""扫描简谱行和头字段，保留每个词元的源码位置。"""

from __future__ import annotations

from .line_tokens import (
    _token_with_offsets,
    _strip_inline_comment,
    _strip_leading_measure_label,
    _is_measure_label_token,
)
import re
from dataclasses import dataclass, field

from ....models.common.messages import msg
from ....models.common.types import (
    SUPPORTED_INSTRUMENT_PROFILES,
    normalize_instrument_profile,
)
from ...notation.jianpu_tokens import (
    MULTI_REST_BAR,
    TUPLET_TOKEN,
    tuplet_token_pattern,
)
from ..measures.chords import _ParsedChords, extract_chord_block
from ..measures.lyrics import _extract_lyric_blocks
from ..measures.measure_cursor import MeasureCursor
from ..notation_types import (
    MAX_TEMPO,
    MIN_TEMPO,
    JianpuOptions,
    JianpuSyntaxError,
    _LyricLine,
    _Token,
    _utf16_length,
)
from ..measures.recovery import _PreviewRecovery


@dataclass(slots=True)
class _Scan:
    options: JianpuOptions = field(default_factory=JianpuOptions)
    tokens: list[_Token] = field(default_factory=list)
    cursor: MeasureCursor = field(default_factory=MeasureCursor)
    saw_score_tokens: bool = False

    def declaration(self, token: _Token) -> None:
        self.tokens.append(token)
        self.cursor.skip_empty = False

    def header(
        self, stripped: str, position: tuple[int, int, int, str], *, preview: bool
    ) -> bool:
        measure = str(self.cursor.current_measure)

        def token(value: str) -> _Token:
            return _token_with_offsets(
                value, position, measure=measure, standalone_line=True
            )

        if re.fullmatch(r"\d+/\d+", stripped):
            if self.saw_score_tokens:
                self.declaration(token(stripped))
            else:
                self._meter(stripped, position)
            return True

        if "=" not in stripped or stripped.startswith(("|", ":", "[", "\\", "^", "$")):
            return False
        return self._field(stripped, position, preview)

    def _field(
        self, stripped: str, position: tuple[int, int, int, str], preview: bool
    ) -> bool:
        measure = str(self.cursor.current_measure)
        key, value = (part.strip() for part in stripped.split("=", 1))
        if key == "1" and _is_key_name(value):
            if self.saw_score_tokens or self.options.key_explicit:
                self.declaration(
                    _token_with_offsets(
                        stripped, position, measure=measure, standalone_line=True
                    )
                )
            else:
                self.options.key = value
                self.options.key_explicit = True
        elif key == "title":
            self._title(value)
        elif key == "tempo" and re.fullmatch(r"[^\s|]+", value):
            self._tempo(stripped, position, measure)
        elif key == "instrument":
            self._instrument(stripped, value, position, preview, measure)
        else:
            return False
        return True

    def _title(self, value: str) -> None:
        self.options.title = value or self.options.title

    def _meter(self, stripped: str, position: tuple[int, int, int, str]) -> None:
        beats, beat_type = map(int, stripped.split("/", 1))
        if beats <= 0 or beat_type <= 0:
            raise JianpuSyntaxError(
                _token_with_offsets(stripped, position),
                msg("diagnostic.meter", value=stripped),
            )
        self.options.beats = beats
        self.options.beat_type = beat_type
        self.options.meter_explicit = True

    def _tempo(
        self, stripped: str, position: tuple[int, int, int, str], measure: str
    ) -> None:
        tempo_token = _token_with_offsets(
            stripped,
            position,
            measure=measure,
            standalone_line=self.saw_score_tokens,
        )
        tempo = _parse_tempo_token(tempo_token)
        if self.saw_score_tokens:
            self.declaration(tempo_token)
        else:
            self.options.tempo = tempo

    def _instrument(
        self,
        stripped: str,
        value: str,
        position: tuple[int, int, int, str],
        preview: bool,
        measure: str,
    ) -> None:
        if value not in SUPPORTED_INSTRUMENT_PROFILES:
            raise JianpuSyntaxError(
                _token_with_offsets(stripped, position),
                msg(
                    "diagnostic.instrument",
                    value=value,
                    options="、".join(SUPPORTED_INSTRUMENT_PROFILES),
                ),
            )
        if preview and self.saw_score_tokens:
            self.tokens.append(
                _token_with_offsets(
                    "instrument=" + value,
                    position,
                    measure=measure,
                    standalone_line=True,
                )
            )
        else:
            self.options.instrument_profile = normalize_instrument_profile(value)

    def body(self, token: _Token) -> None:
        if _is_key_or_time_token(token.value) or _is_tempo_token(token.value):
            self.declaration(token)
            return
        self.tokens.append(token)
        self.saw_score_tokens = True
        self.cursor.advance(token.value)


def _read_new_syntax(
    text: str, *, recovery: _PreviewRecovery | None = None
) -> tuple[JianpuOptions, list[_Token], list[_LyricLine], _ParsedChords]:
    """分开处理头字段、正文和局部错误，所有词元均使用原文 UTF-16 偏移。"""
    scan = _Scan()
    chords, text = extract_chord_block(text, strict=recovery is None)
    lyrics, text = _extract_lyric_blocks(text, recovery=recovery)

    pattern = re.compile(
        rf"\{{[^}}]*\}}|{tuplet_token_pattern('[^$;|]*')}|{MULTI_REST_BAR.pattern}|\|\||\|:|:\||\||&|[^\s|&]+"
        if recovery is not None
        else rf"\{{[^}}]*\}}|{TUPLET_TOKEN.pattern}|{MULTI_REST_BAR.pattern}|\|\||\|:|:\||\||&|[^\s|&]+"
    )
    next_line_start = 0
    for line_no, raw_with_ending in enumerate(text.splitlines(keepends=True), start=1):
        line_start_utf16 = next_line_start
        next_line_start += _utf16_length(raw_with_ending)
        original_line = raw_with_ending.rstrip("\r\n")
        raw_line = _strip_inline_comment(original_line)
        stripped = raw_line.strip()
        if not stripped:
            continue
        raw_line = _strip_leading_measure_label(raw_line)
        stripped = raw_line.strip()
        if not stripped:
            continue
        if stripped.startswith("L:") or re.match(r"^L\d+:", stripped):
            column = len(raw_line) - len(raw_line.lstrip()) + 1
            start = line_start_utf16 + _utf16_length(original_line[: column - 1])
            raise JianpuSyntaxError(
                _Token(stripped.split()[0], line_no, column, start, start + 3),
                msg("diagnostic.oldLyrics"),
            )

        position = (line_no, raw_line.find(stripped), line_start_utf16, original_line)
        if _read_header(scan, stripped, position, recovery):
            continue
        _scan_tokens(scan, pattern, raw_line, position)
    return scan.options, scan.tokens, lyrics, chords


def _is_key_or_time_token(token: str) -> bool:
    return (
        _key_signature_value(token) is not None
        or _time_signature_value(token.strip()) is not None
    )


def _is_tempo_token(token: str) -> bool:
    return bool(re.match(r"^tempo\s*=", token.strip()))


def _parse_tempo_token(token: _Token) -> int:
    match = re.fullmatch(r"tempo\s*=\s*([^\s|]+)", token.value.strip())
    value = match.group(1) if match else ""
    try:
        tempo = int(value)
    except ValueError:
        tempo = 0
    if not MIN_TEMPO <= tempo <= MAX_TEMPO or str(tempo) != value:
        raise JianpuSyntaxError(
            token,
            msg("diagnostic.tempo", minimum=MIN_TEMPO, maximum=MAX_TEMPO, value=value),
        )
    return tempo


def _key_signature_value(token: str) -> str | None:
    match = re.fullmatch(r"1\s*=\s*([A-G](?:#|b)?)", token.strip())
    return match.group(1) if match else None


def _time_signature_value(token: str) -> tuple[int, int] | None:
    match = re.fullmatch(r"(\d+)/(\d+)", token.strip())
    if not match:
        return None
    beats = int(match.group(1))
    beat_type = int(match.group(2))
    if beats <= 0 or beat_type <= 0:
        return None
    return beats, beat_type


def _is_key_name(value: str) -> bool:
    return bool(re.fullmatch(r"[A-G](?:#|b)?", value.strip()))


def _read_header(
    scan: _Scan,
    stripped: str,
    position: tuple[int, int, int, str],
    recovery: _PreviewRecovery | None,
) -> bool:
    try:
        if scan.header(
            stripped,
            position,
            preview=recovery is not None and not recovery.playback,
        ):
            return True
    except JianpuSyntaxError as exc:
        if recovery is None or recovery.playback:
            raise
        recovery.lexical_errors[exc.token.start_utf16 or 0] = exc

        scan.tokens.append(exc.token)
        scan.cursor.saw_token_since_bar = True
        scan.saw_score_tokens = True
        return True
    return False


def _scan_tokens(
    scan: _Scan,
    pattern: re.Pattern[str],
    raw_line: str,
    position: tuple[int, int, int, str],
) -> None:
    line_no, _, line_start_utf16, original_line = position
    original_column = max(original_line.find(raw_line), 0)
    for match in pattern.finditer(raw_line):
        raw_token = match.group(0)
        if _is_measure_label_token(raw_token):
            continue
        token = _token_with_offsets(
            raw_token,
            (line_no, original_column + match.start(), line_start_utf16, original_line),
            measure=str(scan.cursor.current_measure),
        )

        scan.body(token)
