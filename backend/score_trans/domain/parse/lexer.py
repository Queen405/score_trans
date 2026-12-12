"""扫描简谱行和头字段，保留每个词元的源码位置。"""

from __future__ import annotations

import re

from ...models.common.types import (
    ACCEPTED_INSTRUMENT_PROFILES,
    SUPPORTED_INSTRUMENT_PROFILES,
    normalize_instrument_profile,
)
from ..jianpu_tokens import (
    MULTI_REST_BAR,
    TUPLET_TOKEN,
    multi_rest_count,
    tuplet_token_pattern,
)
from .lyrics import _extract_lyric_blocks
from .notation_types import (
    _ENDING_CLOSE_TOKENS,
    _ENDING_OPEN_PATTERN,
    MAX_TEMPO,
    MIN_TEMPO,
    JianpuOptions,
    JianpuSyntaxError,
    _LyricLine,
    _Token,
    _utf16_length,
)
from .recovery import _PreviewRecovery


def _read_new_syntax(
    text: str, *, recovery: _PreviewRecovery | None = None
) -> tuple[JianpuOptions, list[_Token], list[_LyricLine]]:
    """读取新语法，产出 token 流。

    注意：token 的 `measure` 是**整篇文档的累计小节线计数**。按页连续的显示号
    由 `_relabel_measure_numbers` 事后重打，因为准确的分段需要 `parse_jianpu_parts`
    的结果，而解析会失败（文档本身有语法错误时正是最需要正确号号的场景）。
    """
    options = JianpuOptions()
    tokens: list[_Token] = []
    lyrics, text = _extract_lyric_blocks(text, recovery=recovery)
    saw_key = False
    saw_score_tokens = False
    current_measure = 1
    pending_repeat = 1
    saw_token_since_bar = False
    # T8：以下四个状态让 current_measure 的推进对齐 flush_measure 的语义
    # （|:/:| 不产生空小节、:| 之后的空小节吞掉、backward *N 之后的空小节吞掉）。
    skip_empty = False
    repeat_applied_backward = False
    after_repeat_start = False
    has_measures = False
    raw_lines = text.splitlines(keepends=True)
    line_start_utf16 = 0
    line_utf16_starts: list[int] = []
    for raw_line_with_ending in raw_lines:
        line_utf16_starts.append(line_start_utf16)
        line_start_utf16 += _utf16_length(raw_line_with_ending)
    for line_no, raw_with_ending in enumerate(raw_lines, start=1):
        original_line = raw_with_ending.rstrip("\r\n")
        raw_line = original_line
        raw_line = _strip_inline_comment(raw_line)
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
                "旧歌词语法已移除，请使用 /L: .../ 歌词块",
            )
        try:
            if "=" in stripped and not stripped.startswith(
                ("|", ":", "[", "\\", "^", "$")
            ):
                key, value = [part.strip() for part in stripped.split("=", 1)]
                if key == "1" and _is_key_name(value):
                    if saw_score_tokens or saw_key:
                        column = raw_line.find(stripped)
                        tokens.append(
                            _token_with_offsets(
                                stripped,
                                line_no,
                                column,
                                line_utf16_starts[line_no - 1],
                                original_line,
                                measure=str(current_measure),
                                standalone_line=True,
                            )
                        )
                        skip_empty = False
                    else:
                        options.key = value
                        options.key_explicit = True
                        saw_key = True
                    continue
                if key == "title":
                    options.title = value or options.title
                    continue
                if key == "tempo" and re.fullmatch(r"[^\s|]+", value):
                    tempo_token = _token_with_offsets(
                        stripped,
                        line_no,
                        raw_line.find(stripped),
                        line_utf16_starts[line_no - 1],
                        original_line,
                        measure=str(current_measure),
                        standalone_line=saw_score_tokens,
                    )
                    tempo = _parse_tempo_token(tempo_token)
                    if saw_score_tokens:
                        tokens.append(tempo_token)
                        skip_empty = False
                    else:
                        options.tempo = tempo
                    continue
                if key == "instrument":
                    if value not in ACCEPTED_INSTRUMENT_PROFILES:
                        raise JianpuSyntaxError(
                            _token_with_offsets(
                                stripped,
                                line_no,
                                raw_line.find(stripped),
                                line_utf16_starts[line_no - 1],
                                original_line,
                            ),
                            f"不支持的乐器模式 {value}，"
                            "请使用 " + "、".join(SUPPORTED_INSTRUMENT_PROFILES),
                        )
                    if (
                        recovery is not None
                        and not recovery.playback
                        and saw_score_tokens
                    ):
                        tokens.append(
                            _token_with_offsets(
                                "instrument=" + value,
                                line_no,
                                raw_line.find(stripped),
                                line_utf16_starts[line_no - 1],
                                original_line,
                                measure=str(current_measure),
                                standalone_line=True,
                            )
                        )
                    else:
                        options.instrument_profile = normalize_instrument_profile(value)
                    continue
            if re.fullmatch(r"\d+/\d+", stripped):
                beats, beat_type = stripped.split("/", 1)
                if saw_score_tokens:
                    column = raw_line.find(stripped)
                    tokens.append(
                        _token_with_offsets(
                            stripped,
                            line_no,
                            column,
                            line_utf16_starts[line_no - 1],
                            original_line,
                            measure=str(current_measure),
                            standalone_line=True,
                        )
                    )
                    skip_empty = False
                else:
                    if int(beats) <= 0 or int(beat_type) <= 0:
                        raise JianpuSyntaxError(
                            _token_with_offsets(
                                stripped,
                                line_no,
                                raw_line.find(stripped),
                                line_utf16_starts[line_no - 1],
                                original_line,
                            ),
                            f"拍号无效：{stripped}，分子分母必须为正整数",
                        )
                    options.beats = int(beats)
                    options.beat_type = int(beat_type)
                    options.meter_explicit = True
                continue
        except JianpuSyntaxError as exc:
            if recovery is None:
                raise
            if recovery.playback:
                raise
            recovery.lexical_errors[exc.token.start_utf16 or 0] = exc
            tokens.append(exc.token)
            saw_token_since_bar = True
            saw_score_tokens = True
            continue
        for match in re.finditer(
            (
                rf"\{{[^}}]*\}}|{tuplet_token_pattern('[^$;|]*')}|{MULTI_REST_BAR.pattern}|\|\||\|:|:\||\||&|[^\s|&]+"
                if recovery is not None
                else rf"\{{[^}}]*\}}|{TUPLET_TOKEN.pattern}|{MULTI_REST_BAR.pattern}|\|\||\|:|:\||\||&|[^\s|&]+"
            ),
            raw_line,
        ):
            raw_token = match.group(0)
            if _is_measure_label_token(raw_token):
                continue
            original_column = original_line.find(raw_line)
            original_column = max(original_column, 0)
            token = _token_with_offsets(
                raw_token,
                line_no,
                original_column + match.start(),
                line_utf16_starts[line_no - 1],
                original_line,
                measure=str(current_measure),
            )
            tokens.append(token)
            if _is_key_or_time_token(raw_token) or _is_tempo_token(raw_token):
                skip_empty = False
                continue
            saw_score_tokens = True
            if raw_token.startswith("|*"):
                current_measure += multi_rest_count(raw_token) or 1
                pending_repeat = 1
                has_measures = True
                saw_token_since_bar = skip_empty = after_repeat_start = (
                    repeat_applied_backward
                ) = False
            elif raw_token in {"|", "||", "|:", ":|"}:
                # 对齐 flush_measure：有内容才推进 pending_repeat 个号；空小节按规则吞并。
                if saw_token_since_bar:
                    current_measure += pending_repeat
                    has_measures = True
                    after_repeat_start = False
                elif repeat_applied_backward:
                    # backward *N 之后的空小节被吞掉，不再推进。
                    repeat_applied_backward = False
                elif raw_token in {"|", "||"} and not skip_empty:
                    # 非 :| 之后的空小节保留为整小节休止，占 1 个号。
                    current_measure += 1
                    has_measures = True
                    after_repeat_start = False
                # |: / :| 自身的空 flush 不产生小节。
                pending_repeat = 1
                saw_token_since_bar = False
                if raw_token == "|:":
                    after_repeat_start = True
                    skip_empty = False
                elif raw_token == ":|":
                    skip_empty = True
                else:
                    skip_empty = False
            elif re.fullmatch(r"\*\d+", raw_token):
                repeat_n = max(1, int(raw_token[1:]))
                if not saw_token_since_bar and has_measures and not after_repeat_start:
                    # backward：覆盖上一小节的反复次数（扩展占号，不新增小节）。
                    current_measure += repeat_n - 1
                    repeat_applied_backward = True
                else:
                    pending_repeat = repeat_n
            elif (
                _ENDING_OPEN_PATTERN.fullmatch(raw_token)
                or raw_token in _ENDING_CLOSE_TOKENS
            ):
                # 房子标记不占小节内容（对齐主解析：:| 之后 {1.} | 的空小节同样被吞并）。
                pass
            else:
                saw_token_since_bar = True
    return options, tokens, lyrics


def _token_with_offsets(
    value: str,
    line: int,
    column: int,
    line_start_utf16: int,
    original_line: str,
    *,
    measure: str | None = None,
    standalone_line: bool = False,
) -> _Token:
    return _Token(
        value=value,
        line=line,
        column=max(0, column) + 1,
        start_utf16=_utf16_length(original_line[: max(0, column)]) + line_start_utf16,
        end_utf16=_utf16_length(original_line[: max(0, column) + len(value)])
        + line_start_utf16,
        measure=measure,
        standalone_line=standalone_line,
    )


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
            f"tempo 必须是 {MIN_TEMPO} 到 {MAX_TEMPO} 之间的整数：{value}",
        )
    return tempo


def _strip_inline_comment(line: str) -> str:
    comment_start = line.find("//")
    if comment_start < 0:
        return line
    return line[:comment_start]


def _strip_leading_measure_label(line: str) -> str:
    match = re.match(r"^\s*(\d+)([.:：])(?P<gap>\s+|$)", line)
    if match is None:
        return line
    number = int(match.group(1))
    separator = match.group(2)
    # 与 _is_measure_label_token 规则对齐：
    # 冒号分隔（AI 小节编号，如 "272:"）或点号分隔且数字 >7（如 "10."）才按标签剥离；
    # 点号分隔且 0<=N<=7（如 "1."、"0."）按附点音符处理，不剥离（否则吞掉合法音符）。
    if separator in {":", "："}:
        return line[match.end() :]
    if number > 7:
        return line[match.end() :]
    return line


def _is_measure_label_token(token: str) -> bool:
    match = re.fullmatch(r"(\d+)([.:：])", token.strip())
    if match is None:
        return False
    return match.group(2) != "." or int(match.group(1)) > 7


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
