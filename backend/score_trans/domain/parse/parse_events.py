"""解析音符、和弦和装饰音，并标记适用的演奏法。"""

from __future__ import annotations

import re
from fractions import Fraction

from ...models.common.types import (
    InstrumentProfile,
)
from ...models.score import (
    Event,
    GracePosition,
    JianpuPitch,
)
from ..constants import DYNAMICS, MICROTONAL_TOKEN_TO_ALTER
from ..jianpu_tokens import (
    consume_duration_prefix,
    consume_duration_suffix,
    duration_prefix,
)
from ..mark_catalog import PERFORMANCE_MARKS
from ..performance_marks import (
    event_mark_ids,
    get_performance_mark,
    mark_for_token,
    normalize_event_marks,
)
from .notation_types import _contextual_syntax_error, _syntax_error, _Token


def _consume_tuplet_inline_marks(part: str) -> tuple[list[tuple[str, str]], str]:
    marks: list[tuple[str, str]] = []
    work = part.strip()
    while work:
        if work.startswith("^") and len(work) > 1:
            raw = _match_mark_token(work[1:])
            if raw:
                marks.append(_mark_kind_name(raw))
                work = work[len(raw) + 1 :]
                continue
        if work.startswith("\\"):
            dynamic = _match_dynamic_prefix(work[1:])
            if dynamic:
                marks.append(("dynamic", dynamic))
                work = work[len(dynamic) + 1 :]
                continue
        break
    return marks, work


def _apply_inline_marks(
    event: Event,
    marks: list[tuple[str, str]],
) -> None:
    inline_dynamic = next(
        (name for kind, name in reversed(marks) if kind == "dynamic"),
        None,
    )
    if inline_dynamic is not None:
        event.dynamic = inline_dynamic
    event.articulations = _unique_marks(
        list(event.articulations),
        [name for kind, name in marks if kind == "articulation"],
    )
    if event.articulations:
        event.articulation = event.articulations[0]
    event.ornaments = _unique_marks(
        list(event.ornaments),
        [name for kind, name in marks if kind == "ornament"],
    )
    event.technical = _unique_marks(
        list(event.technical),
        [name for kind, name in marks if kind == "technical"],
    )
    event.slide_stop = event.slide_stop or any(
        kind == "spanner" for kind, _name in marks
    )
    normalize_event_marks(event)


def _match_dynamic_prefix(value: str) -> str | None:
    for dynamic in sorted(DYNAMICS, key=len, reverse=True):
        if value.startswith(dynamic):
            return dynamic
    return None


def _parse_grace_mark(
    raw: str, token: _Token
) -> tuple[GracePosition, list[JianpuPitch]] | None:
    match = re.fullmatch(r"\^(?P<position>q|h)\{(?P<body>[^{}]*)\}", raw)
    if match is None:
        return None
    parts = [part.strip() for part in re.split(r"[,，]", match.group("body"))]
    if not parts or any(not part for part in parts):
        raise _syntax_error(
            token,
            "倚音不能为空，请写成 ^q{2}、^q{2,3} 或 ^h{2,3}",
        )
    pitches = [_parse_pitch(part, token) for part in parts]
    position: GracePosition = "before" if match.group("position") == "q" else "after"
    return position, pitches


def _parse_event_token(token: _Token) -> Event:
    raw = token.value
    work = raw.strip()
    slur_start = work.startswith("(")
    if slur_start:
        work = work[1:]
    tie_stop = work.startswith("~")
    if tie_stop:
        work = work[1:]
    tie_start = work.endswith("~")
    if tie_start:
        work = work[:-1]
    slur_stop = work.endswith(")")
    if slur_stop:
        work = work[:-1]
    inline_marks, work = _consume_tuplet_inline_marks(work)
    prefix = duration_prefix(work)
    has_duration_prefix = bool(prefix)
    base_duration, work = consume_duration_prefix(work)
    if has_duration_prefix and work.startswith("."):
        raise _syntax_error(
            token,
            f"时值前缀后的附点 `{token.value}` 非法，附点必须写在音级之后，例如 h4'. 而不是 h.4'",
        )
    duration, work, dotted = consume_duration_suffix(base_duration, work)
    if work.startswith("[") and work.endswith("]"):
        parts = [part.strip() for part in work[1:-1].split("+") if part.strip()]
        if not parts:
            raise _syntax_error(token, "和弦不能为空，请写成 [1+3+5]")
        event = Event(
            kind="note",
            duration=duration,
            pitches=[_parse_pitch(part, token) for part in parts],
        )
        event.pitches.sort(key=lambda pitch: pitch.rank, reverse=True)
    elif work == "0":
        event = Event(kind="rest", duration=duration)
    else:
        event = Event(
            kind="note", duration=duration, pitches=[_parse_pitch(work, token)]
        )
    event.dotted = dotted
    event.tie_start = tie_start
    event.tie_stop = tie_stop
    event.slur_start = slur_start
    event.slur_stop = slur_stop
    event.measure_rest = event.kind == "rest" and prefix == "w"
    if event.measure_rest and (
        duration != base_duration or tie_start or tie_stop or slur_start or slur_stop
    ):
        raise _syntax_error(
            token,
            "全小节休止符 w0 必须保持独立，不能加附点、延长线、延音线或圆滑线",
        )
    if inline_marks:
        _apply_inline_marks(event, inline_marks)
    return event


def _parse_pitch(raw: str, token: _Token) -> JianpuPitch:
    accidental = Fraction(0, 1)
    accidental_text: str | None = None
    value = raw
    microtonal_prefix = next(
        (prefix for prefix in ("tqf", "tqs", "qf", "qs") if value.startswith(prefix)),
        None,
    )
    if microtonal_prefix is not None:
        accidental = MICROTONAL_TOKEN_TO_ALTER[microtonal_prefix]
        accidental_text = microtonal_prefix
        value = value[len(microtonal_prefix) :]
    elif value.startswith("bb"):
        accidental = Fraction(-2, 1)
        accidental_text = "bb"
        value = value[2:]
    elif value.startswith("x"):
        accidental = Fraction(2, 1)
        accidental_text = "x"
        value = value[1:]
    elif value.startswith(("n", "♮")):
        accidental = Fraction(0, 1)
        accidental_text = "n"
        value = value[1:]
    elif value.startswith("#"):
        accidental = Fraction(1, 1)
        accidental_text = "#"
        value = value[1:]
    elif value.startswith("b"):
        accidental = Fraction(-1, 1)
        accidental_text = "b"
        value = value[1:]
    if value.endswith("bb"):
        accidental = Fraction(-2, 1)
        accidental_text = "bb"
        value = value[:-2]
    elif value.endswith("x"):
        accidental = Fraction(2, 1)
        accidental_text = "x"
        value = value[:-1]
    elif value.endswith("#"):
        accidental = Fraction(1, 1)
        accidental_text = "#"
        value = value[:-1]
    elif value.endswith("b"):
        accidental = Fraction(-1, 1)
        accidental_text = "b"
        value = value[:-1]
    octave = value.count("'") - value.count(",")
    value = value.replace("'", "").replace(",", "")
    if value not in {"1", "2", "3", "4", "5", "6", "7"}:
        raise _syntax_error(
            token,
            f"不支持的简谱 token：{token.value}，请使用 1-7、0、#1、qs1、"
            "q1、[1+3+5] 等新语法",
        )
    return JianpuPitch(
        int(value),
        octave=octave,
        accidental=accidental,
        accidental_text=accidental_text,
    )


def _articulation_name(raw: str) -> str:
    return {
        ">": "accent",
        "-": "tenuto",
        ".": "staccato",
        "r": "trill-mark",
        "f": "fermata",
    }.get(raw, raw)


def _ornament_name(raw: str) -> str | None:
    normalized = raw.strip().lower()
    if normalized == "l":
        return "tremolo"
    return None


def _measure_level_mark(raw: str) -> tuple[str, str] | None:
    match = re.fullmatch(r"\(\^([A-Za-z0-9.>\-]{1,2})\)", raw)
    if match is None:
        if raw.startswith("(^") and raw.endswith(")"):
            return "invalid", ""
        return None
    raw_name = match.group(1)
    mark = mark_for_token(raw_name)
    if mark is None or not mark.measure_scope:
        return "invalid", ""
    return mark.category, mark.id


def _mark_kind_name(raw: str) -> tuple[str, str]:
    mark = mark_for_token(raw)
    if mark is not None:
        return mark.category, mark.id
    ornament = _ornament_name(raw)
    if ornament:
        return "ornament", ornament
    return "articulation", _articulation_name(raw)


def _leading_mark_token(value: str) -> str:
    match = re.match(r"\^[A-Za-z0-9.>\-]+", value)
    return match.group(0) if match is not None else value


_MARK_TOKENS = tuple(
    sorted(
        {mark.token for mark in PERFORMANCE_MARKS},
        key=len,
        reverse=True,
    )
)


def _set_slide_direction(
    start: Event,
    stop: Event,
    *,
    instrument_profile: InstrumentProfile,
    token: _Token | None = None,
) -> None:
    if len(start.pitches) != 1 or len(stop.pitches) != 1:
        if instrument_profile == "guzheng":
            raise _contextual_syntax_error(
                token, "古筝有时值滑音 ^lh 只能连接两个单音，不能连接和弦"
            )
        return
    start_rank = start.pitches[0].rank
    stop_rank = stop.pitches[0].rank
    if start_rank == stop_rank:
        if instrument_profile == "guzheng":
            raise _contextual_syntax_error(
                token, "古筝有时值滑音 ^lh 的起止音高不能相同"
            )
        return
    direction = "up" if stop_rank > start_rank else "down"
    start.slide_direction = direction
    stop.slide_direction = direction


def _validate_instrument_mark_target(
    event: Event,
    instrument_profile: InstrumentProfile,
    *,
    token: _Token | None = None,
) -> None:
    if instrument_profile not in {"guzheng", "ruan"}:
        return
    mark_ids = event_mark_ids(
        list(event.articulations),
        list(event.ornaments),
        list(event.technical),
    )
    for mark_id in mark_ids:
        mark = get_performance_mark(mark_id)
        if mark is None or not any(
            profile == instrument_profile for profile, _label in mark.labels
        ):
            continue
        label = mark.label_for(instrument_profile)
        if event.kind != "note":
            raise _contextual_syntax_error(
                token, f"{label}演奏标记 ^{mark.token} 后必须跟随音符"
            )
        if mark.target == "chord" and not event.is_chord:
            raise _contextual_syntax_error(
                token, f"演奏标记 ^{mark.token}（{label}）后必须跟随和弦，例如 [3+5]"
            )


def _match_mark_token(value: str) -> str | None:
    return next((token for token in _MARK_TOKENS if value.startswith(token)), None)


def _append_unique_mark(target: list[str], mark: str) -> None:
    if mark not in target:
        target.append(mark)


def _unique_marks(*mark_groups: list[str]) -> list[str]:
    result: list[str] = []
    for group in mark_groups:
        for mark in group:
            _append_unique_mark(result, mark)
    return result
