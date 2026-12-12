"""按小节写出调拍、分声线正文和歌词。"""

from __future__ import annotations

import logging
from fractions import Fraction

from ...models.common.types import (
    AccidentalMode,
    PolyphonyMode,
    normalize_instrument_profile,
)
from ...models.score import DEFAULT_TEMPO, JianpuScore, TextBlock
from ..jianpu_tokens import (
    DURATION_PREFIXES,
)
from .emission_lanes import _measure_event_groups, _measure_lead_info, _written_measures
from .event_tokens import _events_to_tokens

_VOICE_LANE_SEPARATOR = "&"


logger = logging.getLogger(__name__)


def _lyric_timing_tokens(duration: Fraction, text: str | None = None) -> list[str]:
    if (duration * DURATION_PREFIXES["ddddd"].denominator).denominator != 1:
        body = "0" if text is None else f"{{{text}}}"
        return [f"{duration.numerator}/{duration.denominator}${body}$"]
    remaining = duration
    prefixes = sorted(
        [("", Fraction(1)), *DURATION_PREFIXES.items()],
        key=lambda item: item[1],
        reverse=True,
    )
    tokens: list[str] = []
    while remaining > 0:
        candidate = next(
            ((prefix, value) for prefix, value in prefixes if value <= remaining),
            None,
        )
        if candidate is None:
            raise ValueError(f"无法用歌词时值前缀精确表示时值：{duration}")
        prefix, value = candidate
        is_first_with_text = not tokens and text is not None
        token_text = text if is_first_with_text else "0"
        # ASCII 歌词用花括号语法（h{Twinkle}），避免重新解析时被英文保护
        # 规则吞掉时值前缀。中文歌词继续使用旧格式（q春）。
        if prefix and is_first_with_text and token_text.isascii():
            tokens.append(f"{prefix}{{{token_text}}}")
        else:
            tokens.append(f"{prefix}{token_text}")
        remaining -= value
    return tokens


def _score_to_jianpu_text(
    score: JianpuScore,
    *,
    accidental_mode: AccidentalMode = "auto",
    polyphony_mode: PolyphonyMode = "auto",
) -> str:
    first_measure = score.measures[0] if score.measures else None
    current_key = (
        getattr(first_measure, "target_key", score.target_key)
        if first_measure
        else score.target_key
    )
    current_beats = (
        getattr(first_measure, "beats_per_measure", score.beats)
        if first_measure
        else score.beats
    )
    current_beat_type = (
        getattr(first_measure, "beat_type", score.beat_type)
        if first_measure
        else score.beat_type
    )
    current_tempo = score.tempo or DEFAULT_TEMPO
    lines = [f"1={current_key}", f"{current_beats}/{current_beat_type}"]
    if score.tempo is not None:
        lines.insert(0, f"tempo={score.tempo}")
    instrument_profile = normalize_instrument_profile(score.instrument_profile)
    if instrument_profile != "general":
        lines.insert(0, f"instrument={instrument_profile}")
    if score.title:
        lines.insert(0, f"title={score.title}")
    measure_lines: list[str] = []
    lyrics: list[str] = []
    for measure_index, measure in _written_measures(score):
        (
            lead_tokens,
            _prefix,
            current_key,
            current_beats,
            current_beat_type,
            current_tempo,
            tempo_line,
        ) = _measure_lead_info(
            measure,
            current_key,
            current_beats,
            current_beat_type,
            current_tempo,
            tempo_in_header=measure_index == 0 and score.tempo == measure.tempo,
        )
        if tempo_line is not None:
            measure_lines.append(tempo_line)
        if measure.multi_rest_count > 1:
            next_index = measure_index + measure.multi_rest_count
            next_repeat = (
                next_index < len(score.measures)
                and score.measures[next_index].repeat_start
            )
            lane_count = (
                1 if polyphony_mode == "flatten" else max(1, len(measure.events))
            )
            rests = " & ".join(["w0"] * lane_count)
            measure_lines.append(
                " ".join([*lead_tokens, rests, f"|*{measure.multi_rest_count}"])
                + (" |:" if next_repeat else "")
            )
            continue
        lane_bodies = [
            " ".join(
                _events_to_tokens(
                    measure,
                    lane_events,
                    accidental_mode=accidental_mode,
                    lyrics=lyrics if lane_index == 0 else [],
                )
            )
            for lane_index, lane_events in enumerate(
                _measure_event_groups(
                    score.measures,
                    measure_index,
                    polyphony_mode,
                    has_leading_declaration=bool(lead_tokens or tempo_line),
                )
            )
        ]
        lane_body = f" {_VOICE_LANE_SEPARATOR} ".join(lane_bodies)
        body = " ".join([*lead_tokens, lane_body] if lane_body else lead_tokens)
        repeat_count = getattr(measure, "repeat_count", 1)
        repeat_suffix = f" *{repeat_count}" if repeat_count > 1 else ""
        next_has_start = (
            measure_index + 1 < len(score.measures)
            and score.measures[measure_index + 1].repeat_start
        )
        has_end = getattr(measure, "repeat_end", False)
        if measure_index == 0 and measure.repeat_start:
            prefix = "|: "
        else:
            prefix = ""
        # 跳房子：开房子记号 {N.} 写在小节内容之前（恰好落在小节线之后）。
        ending_start = getattr(measure, "ending_start", None)
        if ending_start:
            body = " ".join(part for part in (f"{{{ending_start}.}}", body) if part)
        # Keep a real page-end stop explicit. An unclosed house can span pages.
        ending_suffix = ""
        if measure.ending_discontinue is not None:
            ending_suffix = " {~.}"
        elif (
            measure.ending_stop is not None
            and not has_end
            and not measure.section_end
            and (
                next_has_start
                or measure_index + 1 == len(score.measures)
                or not score.measures[measure_index + 1].ending_start
            )
        ):
            ending_suffix = " {.}"
        starts_next_after_bar = next_has_start and (
            has_end or measure.section_end or bool(ending_suffix)
        )
        if has_end:
            barline = " :|"
        elif measure.section_end:
            barline = " ||"
        elif next_has_start and not starts_next_after_bar:
            barline = " |:"
        else:
            barline = " |"
        barline += ending_suffix
        if has_end and measure.section_end:
            barline += " ||"
        if starts_next_after_bar:
            barline += " |:"
        measure_lines.append((prefix + body + repeat_suffix + barline).lstrip())
    lines.extend(measure_lines)
    for measure_index, measure in enumerate(score.measures):
        for event in measure.events:
            if event.kind == "rest":
                continue
            for verse, lyric in event.lyrics.items():
                if not any(
                    block.role == "lyric"
                    and block.bbox is None
                    and block.text == lyric
                    and (block.start or Fraction(0)) == (event.start or Fraction(0))
                    and (block.lyric_verse or 1) == verse
                    for block in measure.text_blocks
                ):
                    measure.text_blocks.append(
                        TextBlock(
                            text=lyric,
                            role="lyric",
                            measure_number=measure.display_number,
                            start=event.start,
                            lyric_verse=verse,
                            duration=None,
                        )
                    )
            if (
                event.kind == "note"
                and event.lyric
                and not event.lyrics
                and not any(
                    block.role == "lyric"
                    and block.bbox is None
                    and block.text == event.lyric
                    for block in measure.text_blocks
                )
            ):
                measure.text_blocks.append(
                    TextBlock(
                        text=event.lyric,
                        role="lyric",
                        measure_number=measure.display_number,
                        start=event.start,
                        lyric_verse=1,
                        duration=event.duration,
                    )
                )
    lyric_verses = sorted(
        {
            block.lyric_verse or 1
            for measure in score.measures
            for block in measure.text_blocks
            if block.role == "lyric" and block.bbox is None
        }
    )
    if lyric_verses:
        measure_tokens: list[str] = []
        for measure in score.measures:
            verse_tokens: list[str] = []
            for verse in lyric_verses:
                blocks = sorted(
                    (
                        block
                        for block in measure.text_blocks
                        if block.role == "lyric"
                        and block.bbox is None
                        and (block.lyric_verse or 1) == verse
                    ),
                    key=lambda block: block.start or Fraction(0),
                )
                if not blocks:
                    verse_tokens.append("")
                    continue
                if all(block.duration is None for block in blocks):
                    verse_tokens.append(" ".join(block.text for block in blocks))
                    continue
                cursor = Fraction(0)
                tokens: list[str] = []
                for block in blocks:
                    start = block.start or Fraction(0)
                    if start > cursor:
                        tokens.extend(_lyric_timing_tokens(start - cursor))
                    duration = block.duration or Fraction(1)
                    tokens.extend(_lyric_timing_tokens(duration, block.text))
                    cursor = start + duration
                verse_tokens.append(" ".join(tokens))
            measure_tokens.append(" & ".join(verse_tokens))
        lines.append(f"/L: {' | '.join(measure_tokens)}/")
    return "\n".join(lines)
