"""改写音高核心，保留记号和歌词中的同形字符。"""

from __future__ import annotations

import re
from fractions import Fraction

from ...models.common.types import AccidentalMode
from ...models.score import JianpuPitch
from ..notation.accidentals import pitch_to_token
from ..notation.jianpu_tokens import (
    MULTI_REST_BAR,
    TUPLET_TOKEN,
    consume_duration_prefix,
    grace_pitch_spans,
    pitch_core_spans,
)
from ..parse.syntax.parse_tuplets import _split_tuplet_body
from ..notation.pitch_spelling import (
    jianpu_pitch_to_written,
    written_pitch_to_jianpu_respelled,
)

# 调号 token：1=X（X = [A-G] 后跟至多一个 # 或 b）。
# 词表与解析器 parse/jianpu_text.py 的 _is_key_name 保持一致；放宽会接受
# 1=Bbb 这类解析器拒绝的写法，收紧会漏掉合法的 1=Bb / 1=F#。
_KEY_TOKEN = re.compile(r"1\s*=\s*([A-G](?:#|b)?)")


# 独占一行的调号，用于 _is_metadata_line。
_KEY_LINE = re.compile(r"^1\s*=\s*([A-G](?:#|b)?)")


# token：连音组 $...$、小节线，或一段不含空白与竖线的字符。
_TOKEN = re.compile(
    rf"{TUPLET_TOKEN.pattern}|{MULTI_REST_BAR.pattern}|\|\||\|:|:\||\||[^\s|&]+|&"
)


_BARLINES = {"|", "||", "|:", ":|"}


# 文本里没有任何调号时的管辖调，与 parse/jianpu_text.py 的 JianpuOptions.key
# 默认值一致。两处必须同步：这里判定出的调，就是解析器随后用来读这段文本的调。
_DEFAULT_KEY = "C"


_NATURAL_TEXTS = ("n", "\u266e")


# 前缀变音词表，最长优先（bb 必须先于 b，tqf/tqs 必须先于 qf/qs）。
_PREFIX_ACCIDENTALS: tuple[tuple[str, Fraction], ...] = (
    ("tqf", Fraction(-3, 2)),
    ("tqs", Fraction(3, 2)),
    ("qf", Fraction(-1, 2)),
    ("qs", Fraction(1, 2)),
    ("bb", Fraction(-2, 1)),
    ("x", Fraction(2, 1)),
    ("n", Fraction(0, 1)),
    ("\u266e", Fraction(0, 1)),
    ("#", Fraction(1, 1)),
    ("b", Fraction(-1, 1)),
)


# 后缀变音词表，最长优先。
_SUFFIX_ACCIDENTALS: tuple[tuple[str, Fraction], ...] = (
    ("bb", Fraction(-2, 1)),
    ("x", Fraction(2, 1)),
    ("#", Fraction(1, 1)),
    ("b", Fraction(-1, 1)),
)


def _detect_newline(text: str) -> str:
    """探测原文行尾，输出时原样还原，避免把 CRLF 文档静默改成 LF。"""
    if "\r\n" in text:
        return "\r\n"
    if "\r" in text:
        return "\r"
    return "\n"


def _normalize_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _is_metadata_line(line: str) -> bool:
    stripped = line.strip()
    if not stripped or stripped.startswith("//"):
        return True
    if _is_lyric_or_text_line(stripped):
        return True
    if re.match(r"^title\s*=", stripped):
        return True
    if re.fullmatch(r"tempo\s*=\s*[^\s|]+", stripped):
        return True
    if _KEY_LINE.match(stripped):
        return True
    if re.match(r"^(key|time)\s*=", stripped, re.IGNORECASE):
        return True
    if re.match(r"^\d+\s*/\s*\d+$", stripped):
        return True
    return False


def _is_lyric_or_text_line(line: str) -> bool:
    stripped = line.strip()
    return (
        stripped.startswith(("/L:", "/C:"))
        or stripped.startswith("L:")
        or stripped.startswith("@text ")
    )


def _strip_inline_comment(line: str) -> str:
    comment_start = line.find("//")
    if comment_start < 0:
        return line
    return line[:comment_start]


def _rekey_note_line(
    line: str,
    old_key: str,
    new_key: str,
    accidental_mode: AccidentalMode,
) -> str:
    """转调一行中的音符 token，保留小节线、空白、注释等。"""
    comment_start = line.find("//")
    if comment_start < 0:
        code, comment = line, ""
    else:
        code, comment = line[:comment_start], line[comment_start:]

    def replace(match: re.Match[str]) -> str:
        token = match.group(0)
        if token in _BARLINES or MULTI_REST_BAR.fullmatch(token):
            return token
        return _rekey_event_token(token, old_key, new_key, accidental_mode)

    return _TOKEN.sub(replace, code) + comment


def _token_pitch_spans(token: str) -> list[tuple[int, int]]:
    """Locate pitch cores in normal event tokens and ``$...$`` tuplets."""
    grace = re.fullmatch(r"\^[qh]\{(?P<body>[^{}]*)\}", token)
    if grace is not None:
        offset = grace.start("body")
        return [
            (offset + start, offset + end)
            for start, end in grace_pitch_spans(grace.group("body"))
        ]
    group = TUPLET_TOKEN.fullmatch(token)
    if group is None:
        return pitch_core_spans(token)
    body = group["body"].strip()
    cursor = group.start("body")
    spans: list[tuple[int, int]] = []
    for member in _split_tuplet_body(body):
        position = token.index(member, cursor)
        spans.extend(
            (position + start, position + end)
            for start, end in _token_pitch_spans(member)
        )
        cursor = position + len(member)
    return spans


def _rekey_event_token(
    token: str,
    old_key: str,
    new_key: str,
    accidental_mode: AccidentalMode,
) -> str:
    """转调一个事件 token 内的所有音高核心，其余字符原样保留。

    只替换音高核心的字符区间，因此时值前缀、和弦括号、力度与演奏标记、
    时值延长与附点、圆滑线与延音线都不受影响。
    """
    spans = _token_pitch_spans(token)
    if not spans:
        return token
    pieces: list[str] = []
    cursor = 0
    for start, end in spans:
        pieces.append(token[cursor:start])
        pieces.append(
            _rekey_pitch_core(token[start:end], old_key, new_key, accidental_mode)
        )
        cursor = end
    pieces.append(token[cursor:])
    return "".join(pieces)


def _rekey_pitch_core(
    core: str,
    old_key: str,
    new_key: str,
    accidental_mode: AccidentalMode,
) -> str:
    degree, accidental, octave, is_natural = _parse_pitch_core(core)
    if degree is None:
        return core
    if is_natural:
        # 还原记号表示「取消调号对该音级的变音」，有效变音是 -key_alter，不是 0。
        # 与解析器 parse/jianpu_text.py 中 accidental_text in {"n","♮"} 的处理一致。
        _step, key_alter, _octave = jianpu_pitch_to_written(
            degree, Fraction(0, 1), octave, old_key
        )
        accidental = -key_alter
    step, alter, absolute_octave = jianpu_pitch_to_written(
        degree, accidental, octave, old_key
    )
    new_degree, new_accidental, new_octave = written_pitch_to_jianpu_respelled(
        step, alter, absolute_octave, new_key, accidental_mode=accidental_mode
    )
    return pitch_to_token(
        JianpuPitch(degree=new_degree, accidental=new_accidental, octave=new_octave),
        accidental_mode=accidental_mode,
    )


def _parse_pitch_core(core: str) -> tuple[int | None, Fraction, int, bool]:
    """解析音高核心为 (音级, 变音, 八度, 是否还原记号)。

    前后缀变音的取舍顺序与解析器 _parse_pitch 一致：后缀存在时覆盖前缀。
    """
    work = core
    accidental = Fraction(0, 1)
    is_natural = False
    for text, value in _PREFIX_ACCIDENTALS:
        if work.startswith(text):
            accidental = value
            is_natural = text in _NATURAL_TEXTS
            work = work[len(text) :]
            break
    for text, value in _SUFFIX_ACCIDENTALS:
        if work.endswith(text):
            accidental = value
            is_natural = False
            work = work[: -len(text)]
            break
    octave = work.count("'") - work.count(",")
    digits = work.replace("'", "").replace(",", "")
    if digits not in {"1", "2", "3", "4", "5", "6", "7"}:
        return None, accidental, octave, is_natural
    return int(digits), accidental, octave, is_natural


_CHORD_BLOCK_LINE = re.compile(r"(?m)^[ \t]*/C:")
_CHORD_BRACE_LABEL = re.compile(r"^(?:[whqs]|d{1,5})?\{(?P<label>[^{}]+)\}$")
_CHORD_FRAC_LABEL = re.compile(r"^\d+/\d+\$(?P<label>[^$]+)\$$")


def _bare_chord_label_span(token: str) -> tuple[int, int] | None:
    _delta, body = consume_duration_prefix(token)
    if not body or body == "0":
        return None
    return len(token) - len(body), len(token)


def _chord_label_span(token: str) -> tuple[int, int] | None:
    brace = _CHORD_BRACE_LABEL.fullmatch(token)
    if brace is not None:
        label = brace.group("label")
        return (brace.start("label"), brace.end("label")) if label != "0" else None
    frac = _CHORD_FRAC_LABEL.fullmatch(token)
    if frac is not None:
        inner = frac.group("label")
        if inner.startswith("{") and inner.endswith("}") and len(inner) >= 2:
            inner = inner[1:-1]
            base = frac.start("label") + 1
        else:
            base = frac.start("label")
        return (base, base + len(inner)) if inner and inner != "0" else None
    return _bare_chord_label_span(token)


def _transpose_chord_body(body: str, semitones: int, target_key: str) -> str:
    from ..notation.harmony import (
        chord_display,
        chord_spec_from_label,
        transpose_chord_spec,
    )
    from ..parse.measures.chord_words import chord_token_spans

    replacements: list[tuple[int, int, str]] = []
    for tok_start, tok_end in chord_token_spans(body):
        token = body[tok_start:tok_end]
        if token in {"|", "&"}:
            continue
        span = _chord_label_span(token)
        if span is None:
            continue
        label = token[span[0] : span[1]]
        try:
            spec = chord_spec_from_label(label)
        except ValueError:
            continue
        moved = chord_display(transpose_chord_spec(spec, semitones, target_key))
        replacements.append((tok_start + span[0], tok_start + span[1], moved))
    for start, end, value in reversed(replacements):
        body = body[:start] + value + body[end:]
    return body


def transpose_chord_labels(text: str, semitones: int, target_key: str = "C") -> str:
    """按旋律发声音高的半音位移移动 /C: 和弦根音与低音，保持时值与分段不变。"""
    from ..parse.measures.chords import find_chord_block_end

    out: list[str] = []
    cursor = 0
    for match in _CHORD_BLOCK_LINE.finditer(text):
        if match.start() < cursor:
            continue
        close = find_chord_block_end(text, match.end())
        end = len(text) if close is None else close
        out.append(text[cursor : match.end()])
        out.append(
            _transpose_chord_body(text[match.end() : end], semitones, target_key)
        )
        cursor = end
        if close is None:
            break
    out.append(text[cursor:])
    return "".join(out)
