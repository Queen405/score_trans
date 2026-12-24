"""按小节写出调拍、分声线正文和歌词。"""

from __future__ import annotations

from ....models.common.types import (
    AccidentalMode,
    PolyphonyMode,
    normalize_instrument_profile,
)
from ....models.score import JianpuScore, Measure
from ...notation.measure_meter import effective_meter
from .emission_lanes import WrittenMeasure, _measure_event_groups, written_measures
from .event_tokens import _events_to_tokens
from .chord_text import chord_text
from .lyric_text import lyric_text

_VOICE_LANE_SEPARATOR = "&"


def _header(score: JianpuScore) -> list[str]:
    first = score.measures[0] if score.measures else None
    key = first.target_key if first else score.target_key
    beats, beat_type = (
        effective_meter(first) if first else (score.beats, score.beat_type)
    )
    lines = [f"1={key}", f"{beats}/{beat_type}"]
    if score.tempo is not None:
        lines.insert(0, f"tempo={score.tempo}")
    instrument_profile = normalize_instrument_profile(score.instrument_profile)
    if instrument_profile != "general":
        lines.insert(0, f"instrument={instrument_profile}")
    if score.title:
        lines.insert(0, f"title={score.title}")

    return lines


def _barline(measure: Measure, following: Measure | None) -> str:
    next_has_start = following is not None and following.repeat_start
    has_end = measure.repeat_end
    # 页尾显式闭合的跳房子仍需写出，未闭合的可以延续到下一页。
    ending_suffix = _ending_suffix(measure, following, has_end, next_has_start)
    starts_next_after_bar = next_has_start and (
        has_end or measure.section_end or bool(ending_suffix)
    )
    barline = _bar_symbol(measure, has_end, next_has_start, starts_next_after_bar)
    barline += ending_suffix
    if has_end and measure.section_end:
        barline += " ||"
    if starts_next_after_bar:
        barline += " |:"

    return barline


def _measure_body(
    score: JianpuScore,
    item: WrittenMeasure,
    accidental_mode: AccidentalMode,
    polyphony_mode: PolyphonyMode,
) -> str:
    measure = item.measure
    next_index = item.index + measure.multi_rest_count
    following = score.measures[next_index] if next_index < len(score.measures) else None
    if measure.multi_rest_count > 1:
        return _multi_rest_body(item, following, polyphony_mode)

    groups = _measure_event_groups(
        score.measures,
        item.index,
        polyphony_mode,
        has_leading_declaration=bool(item.lead_tokens or item.tempo_line),
    )
    lane_body = f" {_VOICE_LANE_SEPARATOR} ".join(
        " ".join(
            _events_to_tokens(
                measure, events, accidental_mode=accidental_mode, lane=lane
            )
        )
        for lane, events in enumerate(groups, 1)
    )
    body = " ".join([*item.lead_tokens, lane_body] if lane_body else item.lead_tokens)
    if measure.ending_start:
        body = (f"{{{measure.ending_start}.}} " + body).rstrip()
    repeat_suffix = f" *{measure.repeat_count}" if measure.repeat_count > 1 else ""
    return (item.prefix + body + repeat_suffix + _barline(measure, following)).lstrip()


def _score_to_jianpu_text(
    score: JianpuScore,
    *,
    accidental_mode: AccidentalMode = "auto",
    polyphony_mode: PolyphonyMode = "auto",
) -> str:

    lines = _header(score)
    for item in written_measures(score):
        if item.tempo_line is not None:
            lines.append(item.tempo_line)
        lines.append(_measure_body(score, item, accidental_mode, polyphony_mode))
    if lyrics := lyric_text(score):
        lines.append(lyrics)
    if chords := chord_text(score):
        lines.append(chords)
    return "\n".join(lines)


def _ending_suffix(
    measure: Measure, following: Measure | None, has_end: bool, next_has_start: bool
) -> str:
    ending_suffix = ""
    if measure.ending_discontinue is not None:
        ending_suffix = " {~.}"
    elif (
        measure.ending_stop is not None
        and not has_end
        and not measure.section_end
        and (next_has_start or following is None or not following.ending_start)
    ):
        ending_suffix = " {.}"
    return ending_suffix


def _bar_symbol(
    measure: Measure, has_end: bool, next_has_start: bool, starts_next_after_bar: bool
) -> str:
    if has_end:
        barline = " :|"
    elif measure.section_end:
        barline = " ||"
    elif next_has_start and not starts_next_after_bar:
        barline = " |:"
    else:
        barline = " |"
    return barline


def _multi_rest_body(
    item: WrittenMeasure, following: Measure | None, polyphony_mode: PolyphonyMode
) -> str:
    measure = item.measure
    count = 1 if polyphony_mode == "flatten" else max(1, len(measure.events))
    rests = " & ".join(["w0"] * count)
    body = " ".join([*item.lead_tokens, rests, f"|*{measure.multi_rest_count}"])
    return body + (" |:" if following and following.repeat_start else "")
