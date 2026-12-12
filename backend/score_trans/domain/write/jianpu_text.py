from __future__ import annotations

import hashlib
import json
import logging
import re
from copy import deepcopy
from collections.abc import Iterator
from dataclasses import dataclass
from fractions import Fraction
from math import gcd, lcm

from ...models.common.types import (
    AccidentalMode,
    PolyphonyMode,
    normalize_instrument_profile,
)
from ...models.provenance.entities import JianpuDocument
from ...models.provenance.schemas import TextAnchor
from ...models.score import DEFAULT_TEMPO, Event, JianpuScore, Measure, TextBlock
from ..accidentals import pitch_to_token
from ..constants import DYNAMICS
from ..jianpu_tokens import (
    DURATION_PREFIXES,
    duration_affixes,
    duration_prefix,
    leading_decoration_length,
    tuplet_normal_notes,
)
from ..performance_marks import PERFORMANCE_MARKS, event_mark_ids, mark_token
from ..voices import (
    LaneKey,
    VoicePlan,
    is_grand_staff_name,
    lane_key,
    measure_is_polyphonic,
    measure_lanes,
    preserve_voice_scores,
    split_staff_name,
)

_VOICE_LANE_SEPARATOR = "&"

_CONTINUOUS_SLIDE_TOKEN = mark_token("continuous-slide") or "lh"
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


def score_to_jianpu_text(
    score: JianpuScore,
    *,
    accidental_mode: AccidentalMode = "auto",
    polyphony_mode: PolyphonyMode = "auto",
) -> str:
    return score_to_jianpu_document(
        score, accidental_mode=accidental_mode, polyphony_mode=polyphony_mode
    ).text


def score_to_jianpu_document(
    score: JianpuScore,
    *,
    accidental_mode: AccidentalMode = "auto",
    polyphony_mode: PolyphonyMode = "auto",
) -> JianpuDocument:
    if polyphony_mode == "preserve":
        return scores_to_jianpu_document(
            [score], accidental_mode=accidental_mode, polyphony_mode=polyphony_mode
        )
    serializable_score = _score_with_serializable_slurs(score)
    text = _score_to_jianpu_text(
        serializable_score,
        accidental_mode=accidental_mode,
        polyphony_mode=polyphony_mode,
    )
    return JianpuDocument(
        text=text,
        anchors=_text_anchors(
            serializable_score,
            text,
            accidental_mode=accidental_mode,
            polyphony_mode=polyphony_mode,
        ),
        text_hash=hashlib.sha256(text.encode("utf-8")).hexdigest(),
    )


def scores_to_jianpu_text(
    scores: list[JianpuScore],
    *,
    accidental_mode: AccidentalMode = "auto",
    polyphony_mode: PolyphonyMode = "auto",
) -> str:
    return scores_to_jianpu_document(
        scores, accidental_mode=accidental_mode, polyphony_mode=polyphony_mode
    ).text


def _resolve_multi_voice(
    scores: list[JianpuScore], polyphony_mode: PolyphonyMode
) -> list[JianpuScore]:
    """flatten 模式下的同声部多 voice 处理：拍平为单声部输出并警告。

    Audiveris 等 OMR 常把单声部旋律伪拆成多个 voice（甚至用 ``<backup>``
    造成时间重叠），硬拦截会阻断整个识别流程，故沿用「拍平」行为：由
    ``_events_grouped_by_voice`` 按 voice 分组排序后输出单声部文本，同时
    通过警告日志提示真复调可能丢失信息。auto 模式按小节输出 ``&``；preserve 模式每条声线单独成行。
    """
    if polyphony_mode != "flatten":
        return scores
    for score in scores:
        voices = _collect_voices(score)
        if len(voices) > 1:
            name = score.part_name or f"声部{score.part_index + 1}"
            logger.warning(
                "声部「%s」包含 %d 个 voice，flatten 模式下已拍平为单声部输出"
                "（真复调可能有损）；若需无损请使用 polyphony_mode=auto/preserve。",
                name,
                len(voices),
            )
    return scores


def _collect_voices(score: JianpuScore) -> set[str]:
    voices: set[str] = set()
    for measure in score.measures:
        for event in measure.events:
            if event.kind in ("note", "rest") and event.voice:
                voices.add(event.voice.strip())
    return voices


def scores_to_jianpu_document(
    scores: list[JianpuScore],
    *,
    accidental_mode: AccidentalMode = "auto",
    polyphony_mode: PolyphonyMode = "auto",
    source_tempos_only: bool = False,
    reset_source_tempo: bool = False,
    voice_plan: VoicePlan | None = None,
) -> JianpuDocument:
    if not scores:
        return score_to_jianpu_document(
            JianpuScore(),
            accidental_mode=accidental_mode,
            polyphony_mode="auto",
        )

    if polyphony_mode == "preserve":
        scores = preserve_voice_scores(scores, voice_plan=voice_plan)
        polyphony_mode = "auto"
    scores = _resolve_multi_voice(scores, polyphony_mode)
    scores = [_score_with_serializable_slurs(score) for score in scores]
    if source_tempos_only:
        for part_index, score in enumerate(scores):
            for measure in score.measures:
                if part_index or not measure.tempo_declared:
                    measure.tempo = None
            score.tempo = score.measures[0].tempo if score.measures else None
            if not part_index and score.tempo is None and reset_source_tempo:
                score.tempo = DEFAULT_TEMPO

    has_page_info = any(s.page_input_file_name for s in scores) or (
        scores[0].page_count > 1 if scores else False
    )

    part_anchors: list[list[TextAnchor]] = []
    part_offsets: list[int] = []
    source_staves: dict[tuple[int, str], set[str]] = {}
    source_parts_by_name: dict[tuple[int, str], set[str]] = {}
    for score in scores:
        if score.musicxml_part_id and score.part_staff:
            source_staves.setdefault(
                (score.page_index, score.musicxml_part_id), set()
            ).add(score.part_staff)
        if score.musicxml_part_id and is_grand_staff_name(score.part_name):
            name, _ = split_staff_name(score.part_name)
            source_parts_by_name.setdefault(
                (score.page_index, " ".join(name.casefold().split())), set()
            ).add(score.musicxml_part_id)

    full_text = ""
    current_page_index = -1
    part_in_page = 0
    for index, score in enumerate(scores):
        part_text = _score_to_jianpu_text(
            score, accidental_mode=accidental_mode, polyphony_mode=polyphony_mode
        )
        part_anchors.append(
            _text_anchors_raw(
                score,
                part_text,
                accidental_mode=accidental_mode,
                polyphony_mode=polyphony_mode,
            )
        )
        if has_page_info and score.page_index != current_page_index:
            page_number = score.page_index + 1
            name_suffix = ""
            if score.page_input_file_name:
                name_suffix = f" name={json.dumps(score.page_input_file_name, ensure_ascii=False)}"
            full_text += f"// @page {page_number}{name_suffix}\n"
            current_page_index = score.page_index
            part_in_page = 0
        part_in_page += 1
        name, existing_staff = split_staff_name(score.part_name)
        staff = score.part_staff
        if existing_staff:
            name = score.part_name
        elif (
            staff
            and staff.isdigit()
            and (
                not score.musicxml_part_id
                or len(
                    source_staves.get((score.page_index, score.musicxml_part_id), ())
                )
                > 1
            )
        ):
            name = f"{name} (staff {staff})"
        elif (
            len(
                source_parts_by_name.get(
                    (score.page_index, " ".join(name.casefold().split())), ()
                )
            )
            > 1
        ):
            # Keep two separately imported same-named performers distinguishable.
            name = f"{name} (staff 1)"
        encoded_name = json.dumps(name, ensure_ascii=False)
        marker = f"// @part {part_in_page} name={encoded_name}"
        full_text += marker + "\n"
        part_offsets.append(len(full_text))
        full_text += part_text
        if index < len(scores) - 1:
            full_text += "\n"
    all_anchors: list[TextAnchor] = []
    for index, anchors in enumerate(part_anchors):
        offset = part_offsets[index]
        for anchor in anchors:
            anchor.start_utf16 += offset
            anchor.end_utf16 += offset
            all_anchors.append(anchor)

    for anchor in all_anchors:
        anchor.start_utf16 = _utf16_offset(full_text, anchor.start_utf16)
        anchor.end_utf16 = _utf16_offset(full_text, anchor.end_utf16)
    all_anchors.sort(key=lambda a: (a.start_utf16, a.end_utf16))

    return JianpuDocument(
        text=full_text,
        anchors=all_anchors,
        text_hash=hashlib.sha256(full_text.encode("utf-8")).hexdigest(),
    )


def _score_with_serializable_slurs(score: JianpuScore) -> JianpuScore:
    adjusted = deepcopy(score)
    pending_start: Event | None = None
    pending_lane: LaneKey | None = None
    dropped_starts = 0
    dropped_stops = 0

    for measure in adjusted.measures:
        measure.events = _events_grouped_by_voice(measure.events)
        for event in measure.events:
            # 连音线只能在同一 (staff, voice) 声线内配对，跨声线强制断开，
            # 避免大谱表两个 staff 同用 voice 编号时串线。
            current_lane = lane_key(event)
            if pending_start is not None and current_lane != pending_lane:
                dropped_starts += 1
                pending_start = None
                pending_lane = None
            if event.kind == "note" and not event.pitches:
                logger.warning(
                    "小节 %s 含无音高 note，简谱文本按休止符输出",
                    measure.source_number,
                )
                event.kind = "rest"
            if event.dynamic and event.dynamic not in DYNAMICS:
                logger.warning(
                    "小节 %s 含不支持的力度 %s，简谱文本已忽略",
                    measure.source_number,
                    event.dynamic,
                )
                event.dynamic = None
            if event.kind == "rest" and event.hidden:
                continue
            if event.kind == "rest":
                event.lyric = None
                event.lyrics.clear()
            source_start = event.slur_start
            source_stop = event.slur_stop
            event.slur_start = False
            event.slur_stop = False

            if source_stop:
                if pending_start is None:
                    dropped_stops += 1
                else:
                    pending_start.slur_start = True
                    event.slur_stop = True
                    pending_start = None
                    pending_lane = None

            if source_start:
                if pending_start is not None or event.slur_stop:
                    dropped_starts += 1
                else:
                    pending_start = event
                    pending_lane = current_lane

    if pending_start is not None:
        dropped_starts += 1
    if dropped_starts or dropped_stops:
        logger.warning(
            "简谱文本仅支持非嵌套连音线，已忽略 %d 个起点和 %d 个终点",
            dropped_starts,
            dropped_stops,
        )
    return adjusted


def _events_grouped_by_voice(events: list[Event]) -> list[Event]:
    def key(
        item: tuple[int, Event],
    ) -> tuple[tuple[int, int | str], tuple[int, int | str], Fraction, int]:
        index, event = item
        voice = (event.voice or "1").strip()
        voice_key: tuple[int, int | str] = (
            (0, int(voice)) if voice.isdigit() else (1, voice)
        )
        staff = (event.staff or "").strip()
        staff_key: tuple[int, int | str] = (
            (0, int(staff)) if staff.isdigit() else (1, staff)
        )
        return (voice_key, staff_key, event.start or Fraction(0, 1), index)

    return [event for _index, event in sorted(enumerate(events), key=key)]


def _fill_lane_gaps(measure: Measure, events: list[Event]) -> list[Event]:
    """为声线补间/补尾休止符，使每条声线的时长等于小节时值。

    声线内事件按 (start, 原序) 排列；``<forward>`` 或 hidden/generated
    事件留下的空隙以普通休止符填补，保证 ``&`` 分隔的各声线时间对齐。
    """
    filled: list[Event] = []
    cursor = Fraction(0, 1)
    for event in events:
        start = event.start if event.start is not None else cursor
        if start > cursor:
            filled.append(Event(kind="rest", duration=start - cursor))
        filled.append(event)
        end = start + event.duration
        if end > cursor:
            cursor = end
    tail = measure.duration - cursor
    if tail > 0:
        filled.append(Event(kind="rest", duration=tail))
    return filled


def _measure_emission_lanes(
    measure: Measure, polyphony_mode: PolyphonyMode
) -> list[list[Event]] | None:
    """返回按声线拆分的事件列表（含补全休止符）；无需拆分时返回 None。

    - flatten：一律不拆分（旧拍平行为）。
    - auto：仅当不同 voice 在同一 staff 上时间重叠（真复调）才拆分；
      OMR 伪拆的顺序 voice 仍合并为单线。
    """
    if polyphony_mode == "flatten":
        return None
    lanes = measure_lanes(measure)
    if len(lanes) < 2:
        return None
    if not measure_is_polyphonic(measure):
        return None
    return [_fill_lane_gaps(measure, events) for _key, events in lanes]


def _measure_event_groups(
    measures: list[Measure],
    index: int,
    polyphony_mode: PolyphonyMode,
    *,
    has_leading_declaration: bool,
) -> list[list[Event]]:
    measure = measures[index]
    lanes = _measure_emission_lanes(measure, polyphony_mode)
    if lanes is not None:
        return lanes
    if polyphony_mode == "flatten" and measure_is_polyphonic(measure):
        return [measure.events]

    # Emit unoccupied intervals such as <forward>. Explicit hidden rests still
    # advance the source cursor so deleting a glyph leaves no visible rest.
    events: list[Event] = []
    cursor = Fraction(0)
    for event in measure.events:
        start = event.start if event.start is not None else cursor
        if event.kind == "rest" and event.hidden and event.tuplet_id is None:
            if not event.measure_rest:
                cursor = max(cursor, start + event.duration)
            continue
        if start > cursor:
            events.append(Event(kind="rest", duration=start - cursor))
            cursor = start
        events.append(event)
        cursor += event.duration
    if events:
        return [events]

    previous = measures[index - 1] if index > 0 else None
    follows_bare_repeat_end = (
        previous is not None
        and previous.repeat_end
        and not previous.section_end
        and not measure.repeat_start
        and not has_leading_declaration
    )
    ends_at_next_repeat_start = (
        index + 1 < len(measures)
        and measures[index + 1].repeat_start
        and not measure.section_end
        and measure.ending_stop is None
        and measure.ending_discontinue is None
    )
    if (
        measure.repeat_end
        or measure.repeat_count > 1
        or follows_bare_repeat_end
        or ends_at_next_repeat_start
    ):
        # These repeat boundaries can consume a bare barline or attach to the previous measure.
        full_rest = next(
            (
                event
                for event in measure.events
                if event.hidden and _full_measure_rest([event], measure) is event
            ),
            None,
        )
        events.append(
            full_rest
            or Event(
                kind="rest", duration=measure.duration, hidden=True, measure_rest=True
            )
        )
    return [events]


def _measure_lead_info(
    measure: Measure,
    current_key: str,
    current_beats: int,
    current_beat_type: int,
    current_tempo: int | None,
    *,
    tempo_in_header: bool = False,
) -> tuple[list[str], str, str, int, int, int | None, str | None]:
    lead_tokens: list[str] = []
    tempo_line: str | None = None
    if measure.tempo is not None and (
        measure.tempo != current_tempo
        or (measure.tempo_declared and not tempo_in_header)
    ):
        tempo_line = f"tempo={measure.tempo}"
        current_tempo = measure.tempo
    if measure.target_key != current_key:
        lead_tokens.append(f"1={measure.target_key}")
        current_key = measure.target_key
    if (
        measure.beats_per_measure != current_beats
        or measure.beat_type != current_beat_type
    ):
        lead_tokens.append(f"{measure.beats_per_measure}/{measure.beat_type}")
        current_beats = measure.beats_per_measure
        current_beat_type = measure.beat_type
    return (
        lead_tokens,
        "",
        current_key,
        current_beats,
        current_beat_type,
        current_tempo,
        tempo_line,
    )


def _lead_skip_length(lead_tokens: list[str], prefix: str) -> int:
    if not lead_tokens:
        return len(prefix)
    return len(prefix) + len(" ".join(lead_tokens)) + 1


def _events_to_tokens(
    measure: Measure,
    events: list[Event],
    *,
    accidental_mode: AccidentalMode,
    lyrics: list[str],
) -> list[str]:
    tokens: list[str] = []
    full_rest = _full_measure_rest(events, measure)
    index = 0
    while index < len(events):
        event = events[index]
        if event.kind == "rest" and event.hidden and event.tuplet_id is None:
            if event is full_rest:
                tokens.append(_event_to_token(event, full_measure_rest=True))
            index += 1
            continue
        if event.tuplet_start and event.tuplet_count:
            group = _collect_tuplet_events(events, index)
            if _is_complete_tuplet(group):
                tokens.append(_tuplet_to_token(group, accidental_mode=accidental_mode))
                index += len(group)
                continue
        if event.dynamic:
            tokens.append(f"\\{event.dynamic}")
        tokens.extend(_grace_mark_tokens(event, accidental_mode))
        if event.trill_start:
            tokens.append("^rl")
        if event.trill_stop:
            tokens.append("^re")
        articulations = list(
            event.articulations or ([event.articulation] if event.articulation else [])
        )
        for mark in event_mark_ids(
            articulations,
            list(event.ornaments),
            list(event.technical),
        ):
            if mark == "trill-mark" and event.trill_start:
                continue
            token = mark_token(mark)
            if token:
                tokens.append(f"^{token}")
        if event.slide_stop:
            tokens.append(f"^{_CONTINUOUS_SLIDE_TOKEN}")
        tokens.append(
            _event_to_token(
                event,
                accidental_mode=accidental_mode,
                full_measure_rest=event is full_rest,
            )
        )
        index += 1
    return tokens


def _written_measures(score: JianpuScore) -> Iterator[tuple[int, Measure]]:
    index = 0
    while index < len(score.measures):
        measure = score.measures[index]
        yield index, measure
        index += measure.multi_rest_count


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


def _text_anchors(
    score: JianpuScore,
    text: str,
    *,
    accidental_mode: AccidentalMode,
    polyphony_mode: PolyphonyMode = "auto",
) -> list[TextAnchor]:
    anchors = _text_anchors_raw(
        score,
        text,
        accidental_mode=accidental_mode,
        polyphony_mode=polyphony_mode,
    )
    for anchor in anchors:
        anchor.start_utf16 = _utf16_offset(text, anchor.start_utf16)
        anchor.end_utf16 = _utf16_offset(text, anchor.end_utf16)
    anchors.sort(key=lambda anchor: (anchor.start_utf16, anchor.end_utf16))
    return anchors


def _text_anchors_raw(
    score: JianpuScore,
    text: str,
    *,
    accidental_mode: AccidentalMode,
    polyphony_mode: PolyphonyMode = "auto",
) -> list[TextAnchor]:
    if not score.measures:
        return []

    lines = text.splitlines(keepends=True)
    lyric_line_count = sum(1 for line in lines if "/L:" in line)
    written_measures = list(_written_measures(score))
    current_tempo = score.tempo or DEFAULT_TEMPO
    tempo_line_count = 0
    for measure_index, measure in written_measures:
        (
            _lead_tokens,
            _prefix,
            _current_key,
            _current_beats,
            _current_beat_type,
            current_tempo,
            tempo_line,
        ) = _measure_lead_info(
            measure,
            measure.target_key,
            measure.beats_per_measure,
            measure.beat_type,
            current_tempo,
            tempo_in_header=measure_index == 0 and score.tempo == measure.tempo,
        )
        tempo_line_count += int(tempo_line is not None)
    first_measure_line = (
        len(lines) - len(written_measures) - tempo_line_count - lyric_line_count
    )
    if first_measure_line < 0:
        return []

    anchors: list[TextAnchor] = []
    seen: set[tuple[str, int, int, str]] = set()
    line_offset = sum(len(line) for line in lines[:first_measure_line])
    first_measure = score.measures[0]
    current_key = first_measure.target_key
    current_beats = first_measure.beats_per_measure
    current_beat_type = first_measure.beat_type
    current_tempo = score.tempo or DEFAULT_TEMPO
    line_index = first_measure_line
    for measure_index, measure in written_measures:
        (
            lead_tokens,
            prefix,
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
            line_offset += len(lines[line_index])
            line_index += 1
        line = lines[line_index].rstrip("\r\n")
        if measure_index == 0 and measure.repeat_start:
            prefix = "|: "
        event_cursor = _lead_skip_length(lead_tokens, prefix)
        if measure.multi_rest_count > 1:
            positions = [match.start() for match in re.finditer(r"\bw0\b", line)]
            for rest in score.measures[
                measure_index : measure_index + measure.multi_rest_count
            ]:
                for lane, event in enumerate(rest.events):
                    position = positions[min(lane, len(positions) - 1)]
                    _append_event_anchors(
                        anchors,
                        seen,
                        event,
                        "w0",
                        line_offset + position,
                        line,
                        position,
                        position,
                        accidental_mode,
                    )
            line_offset += len(lines[line_index])
            line_index += 1
            continue
        event_groups = _measure_event_groups(
            score.measures,
            measure_index,
            polyphony_mode,
            has_leading_declaration=bool(lead_tokens or tempo_line),
        )
        for lane_index, events in enumerate(event_groups):
            if lane_index > 0:
                separator = line.find(_VOICE_LANE_SEPARATOR, event_cursor)
                if separator >= 0:
                    event_cursor = separator + 1
            event_cursor = _collect_measure_line_anchors(
                anchors,
                seen,
                line,
                line_offset,
                event_cursor,
                events,
                measure,
                accidental_mode=accidental_mode,
            )
        line_offset += len(lines[line_index])
        line_index += 1
    return anchors


def _collect_measure_line_anchors(
    anchors: list[TextAnchor],
    seen: set[tuple[str, int, int, str]],
    line: str,
    line_offset: int,
    event_cursor: int,
    events: list[Event],
    measure: Measure,
    *,
    accidental_mode: AccidentalMode,
) -> int:
    index = 0
    full_rest = _full_measure_rest(events, measure)
    while index < len(events):
        event = events[index]
        if (
            event is not full_rest
            and event.kind == "rest"
            and event.hidden
            and event.tuplet_id is None
        ):
            index += 1
            continue
        group = (
            _collect_tuplet_events(events, index)
            if event.tuplet_start and event.tuplet_count
            else []
        )
        if _is_complete_tuplet(group):
            plan = _tuplet_emission_plan(group, accidental_mode=accidental_mode)
            group_open = line.find("$", event_cursor)
            group_close = line.find("$", group_open + 1) if group_open >= 0 else -1
            if group_close >= 0:
                event_cursor = group_open + 1
            slur_start = group_open - len(plan.length_prefix) - 1
            slur_end = group_close + 1
            for group_event, token in zip(group, plan.bodies):
                position = line.find(
                    token,
                    event_cursor,
                    group_close if group_close >= 0 else len(line),
                )
                if position < 0:
                    if group_close < 0:
                        event_cursor = _advance_past_text_tokens(line, event_cursor)
                    continue
                _append_event_anchors(
                    anchors,
                    seen,
                    group_event,
                    token,
                    line_offset + position,
                    line,
                    event_cursor,
                    position,
                    accidental_mode,
                )
                event_cursor = position + len(token)
            if (
                plan.external_start is not None
                and slur_start >= 0
                and line[slur_start] == "("
            ):
                for source_id in group[plan.external_start].source_roles.get(
                    "slur_start", []
                ):
                    _append_anchor(
                        anchors,
                        seen,
                        source_id,
                        line_offset + slur_start,
                        line_offset + slur_start + 1,
                        "slur",
                    )
            if (
                plan.external_stop is not None
                and group_close >= 0
                and slur_end < len(line)
                and line[slur_end] == ")"
            ):
                for source_id in group[plan.external_stop].source_roles.get(
                    "slur_stop", []
                ):
                    _append_anchor(
                        anchors,
                        seen,
                        source_id,
                        line_offset + slur_end,
                        line_offset + slur_end + 1,
                        "slur",
                    )
            if group_close >= 0:
                event_cursor = slur_end + int(plan.external_stop is not None)
            index += len(group)
            continue

        token = _event_to_token(
            event,
            accidental_mode=accidental_mode,
            full_measure_rest=event is full_rest,
        )
        position = line.find(token, event_cursor)
        if position < 0:
            event_cursor = _advance_past_text_tokens(
                line,
                event_cursor,
                count=_rendered_event_token_count(event),
            )
            index += 1
            continue
        _append_event_anchors(
            anchors,
            seen,
            event,
            token,
            line_offset + position,
            line,
            event_cursor,
            position,
            accidental_mode,
        )
        event_cursor = position + len(token)
        index += 1
    return event_cursor


def _append_event_anchors(
    anchors: list[TextAnchor],
    seen: set[tuple[str, int, int, str]],
    event: Event,
    token: str,
    absolute_start: int,
    line: str,
    segment_start: int,
    token_start: int,
    accidental_mode: AccidentalMode,
) -> None:
    group_open = token.find("$")
    if group_open < 0:
        grace_prefix = " ".join(_grace_mark_tokens(event, accidental_mode))
        body_start = (
            len(grace_prefix) + 1
            if grace_prefix and token.startswith(grace_prefix + " ")
            else 0
        )
        body_start += leading_decoration_length(token[body_start:])
    else:
        body_start = group_open + 1
    body_start += len(duration_prefix(token[body_start:]))
    if event.kind == "rest":
        body_offset = token.find("0", body_start)
        for source_id in event.source_roles.get("note", []):
            _append_anchor(
                anchors,
                seen,
                source_id,
                absolute_start + body_offset,
                absolute_start + body_offset + 1,
                "rest",
            )
    else:
        pitch_cursor = body_start
        for pitch in event.pitches:
            pitch_token = pitch_to_token(pitch, accidental_mode=accidental_mode)
            pitch_offset = token.find(pitch_token, pitch_cursor)
            if pitch_offset < 0:
                continue
            degree_match = re.search(r"[1-7]", pitch_token)
            if degree_match and pitch.source_id:
                start = absolute_start + pitch_offset + degree_match.start()
                _append_anchor(anchors, seen, pitch.source_id, start, start + 1, "note")
            if pitch.accidental_source_id:
                accidental_span = _accidental_span(pitch_token)
                if accidental_span:
                    _append_anchor(
                        anchors,
                        seen,
                        pitch.accidental_source_id,
                        absolute_start + pitch_offset + accidental_span[0],
                        absolute_start + pitch_offset + accidental_span[1],
                        "accidental",
                    )
                elif degree_match:
                    # In auto mode, a written accidental can be represented by
                    # the target-key spelling without an explicit #/b/n token.
                    # Keep the source clickable by anchoring it to the pitch
                    # digit instead of reporting it as an unmapped symbol.
                    degree_start = absolute_start + pitch_offset + degree_match.start()
                    _append_anchor(
                        anchors,
                        seen,
                        pitch.accidental_source_id,
                        degree_start,
                        degree_start + 1,
                        "accidental",
                    )
            pitch_cursor = pitch_offset + len(pitch_token)

    if event.slur_start:
        offset = token.find("(")
        if offset >= 0:
            for source_id in event.source_roles.get("slur_start", []):
                _append_anchor(
                    anchors,
                    seen,
                    source_id,
                    absolute_start + offset,
                    absolute_start + offset + 1,
                    "slur",
                )
    if event.slur_stop:
        offset = token.rfind(")")
        if offset >= 0:
            for source_id in event.source_roles.get("slur_stop", []):
                _append_anchor(
                    anchors,
                    seen,
                    source_id,
                    absolute_start + offset,
                    absolute_start + offset + 1,
                    "slur",
                )
    if event.tie_start:
        offset = token.rfind("~")
        if offset >= 0:
            for source_id in _role_sources_with_fallback(
                event, "tie_start", "slur_start"
            ):
                _append_anchor(
                    anchors,
                    seen,
                    source_id,
                    absolute_start + offset,
                    absolute_start + offset + 1,
                    "tie",
                )
    if event.tie_stop:
        offset = token.find("~")
        if offset >= 0:
            for source_id in _role_sources_with_fallback(
                event, "tie_stop", "slur_stop"
            ):
                _append_anchor(
                    anchors,
                    seen,
                    source_id,
                    absolute_start + offset,
                    absolute_start + offset + 1,
                    "tie",
                )

    if event.dotted:
        dot_offsets = [index for index, value in enumerate(token) if value == "."]
        if dot_offsets:
            dot_sources = event.source_roles.get("augmentation_dot", [])
            for dot_offset, source_id in zip(
                dot_offsets, dot_sources[: event.dotted], strict=False
            ):
                _append_anchor(
                    anchors,
                    seen,
                    source_id,
                    absolute_start + dot_offset,
                    absolute_start + dot_offset + 1,
                    "augmentation_dot",
                )

    # Ordinary event tokens exclude prefix marks, while tuplet bodies include them.
    # Search through the token as well so dynamics/articulations inside $...$ groups
    # receive the same source anchors as their counterparts outside the group.
    prefix = line[segment_start : token_start + len(token)]
    prefix_base = absolute_start - (token_start - segment_start)
    _append_prefix_role_anchors(
        anchors,
        seen,
        event,
        prefix,
        prefix_base,
    )


def _role_sources_with_fallback(
    event: Event,
    role: str,
    fallback_role: str,
) -> list[str]:
    return event.source_roles.get(role) or event.source_roles.get(fallback_role, [])


def _append_prefix_role_anchors(
    anchors: list[TextAnchor],
    seen: set[tuple[str, int, int, str]],
    event: Event,
    prefix: str,
    absolute_start: int,
) -> None:
    search_from = 0
    if event.dynamic:
        dynamic_token = f"\\{event.dynamic}"
        offset = prefix.find(dynamic_token, search_from)
        if offset >= 0:
            for source_id in event.source_roles.get("dynamic", []):
                _append_anchor(
                    anchors,
                    seen,
                    source_id,
                    absolute_start + offset,
                    absolute_start + offset + len(dynamic_token),
                    "dynamic",
                )
            search_from = offset + len(dynamic_token)

    role_marks = (
        ("articulation", list(event.articulations)),
        ("ornament", list(event.ornaments)),
        ("technical", list(event.technical)),
    )
    for role, marks in role_marks:
        sources = event.source_roles.get(role, [])
        for source_id, mark in zip(sources, marks):
            mark_text = mark_token(mark)
            if not mark_text:
                continue
            rendered = f"^{mark_text}"
            offset = prefix.find(rendered, search_from)
            if offset < 0:
                offset = prefix.find(rendered)
            if offset < 0:
                continue
            _append_anchor(
                anchors,
                seen,
                source_id,
                absolute_start + offset,
                absolute_start + offset + len(rendered),
                role,
            )
            search_from = offset + len(rendered)


def _accidental_span(token: str) -> tuple[int, int] | None:
    degree = re.search(r"[1-7]", token)
    if degree is None:
        return None
    if degree.start() > 0:
        return (0, degree.start())
    suffix = re.search(r"(?:bb|x|#|b)$", token)
    if suffix:
        return suffix.span()
    return None


def _advance_past_text_tokens(line: str, cursor: int, *, count: int = 1) -> int:
    current = cursor
    for _index in range(max(1, count)):
        match = re.search(r"\S+", line[current:])
        if match is None:
            return len(line)
        current += match.end()
    return current


def _rendered_event_token_count(event: Event) -> int:
    count = 1
    if event.dynamic:
        count += 1
    all_marks = list(
        event.articulations or ([event.articulation] if event.articulation else [])
    )
    count += sum(
        1
        for mark in event_mark_ids(
            all_marks,
            list(event.ornaments),
            list(event.technical),
        )
        if mark_token(mark)
    )
    if event.slide_stop:
        count += 1
    return count


def _append_anchor(
    anchors: list[TextAnchor],
    seen: set[tuple[str, int, int, str]],
    source_id: str,
    start: int,
    end: int,
    role: str,
) -> None:
    if start < 0 or end <= start:
        return
    key = (source_id, start, end, role)
    if key in seen:
        return
    seen.add(key)
    anchors.append(
        TextAnchor(
            source_id=source_id,
            start_utf16=start,
            end_utf16=end,
            role=role,
        )
    )


def _utf16_offset(text: str, offset: int) -> int:
    return len(text[:offset].encode("utf-16-le")) // 2


def _event_to_token(
    event: Event,
    *,
    accidental_mode: AccidentalMode = "auto",
    full_measure_rest: bool = False,
) -> str:
    if full_measure_rest:
        return "w0"
    if event.kind == "rest":
        body = "0"
    else:
        tokens = [
            pitch_to_token(pitch, accidental_mode=accidental_mode)
            for pitch in event.pitches
        ]
        body = (
            "[" + "+".join(tokens) + "]"
            if len(tokens) > 1
            else tokens[0]
            if tokens
            else "0"
        )
    try:
        prefix, suffix = duration_affixes(
            event.duration, allow_whole=event.kind != "rest"
        )
    except ValueError:
        if event.duration <= 0:
            raise
        tie_in = "~" if event.tie_stop else ""
        tie_out = "~" if event.tie_start else ""
        slur_in = "(" if event.slur_start else ""
        slur_out = ")" if event.slur_stop else ""
        length = f"{event.duration.numerator}/{event.duration.denominator}"
        return f"{slur_in}{length}${tie_in}{body}{tie_out}${slur_out}"
    body = prefix + body + suffix
    if event.tie_stop:
        body = "~" + body
    if event.slur_start:
        body = "(" + body
    if event.slur_stop:
        body = body + ")"
    if event.tie_start:
        body = body + "~"
    return body


def _full_measure_rest(events: list[Event], measure: Measure) -> Event | None:
    if len(events) != 1:
        return None
    event = events[0]
    if (
        event.kind == "rest"
        and event.measure_rest
        and not event.start
        and event.duration == measure.duration
        and event.tuplet_id is None
        and not event.tuplet_start
    ):
        return event
    return None


def _collect_tuplet_events(events: list[Event], start_index: int) -> list[Event]:
    first = events[start_index]
    group = [first]
    tuplet_id = first.tuplet_id
    declared_count = max(1, first.tuplet_count or 1)
    for event in events[start_index + 1 :]:
        if tuplet_id is None:
            if len(group) >= declared_count:
                break
            if event.tuplet_id is not None or event.tuplet_start:
                break
        elif event.tuplet_id != tuplet_id:
            break
        group.append(event)
        if event.tuplet_stop:
            break
    return group


def _is_complete_tuplet(events: list[Event]) -> bool:
    if len(events) < 2:
        return False
    first = events[0]
    if first.tuplet_id is None:
        # An in-memory group without span IDs can declare its member count on
        # the first event. Collection stops at that count or a new group.
        return len(events) == first.tuplet_count or events[-1].tuplet_stop
    return events[-1].tuplet_stop and all(
        (event.tuplet_count, event.tuplet_normal_count)
        == (first.tuplet_count, first.tuplet_normal_count)
        for event in events
    )


@dataclass(slots=True)
class _TupletEmission:
    length_prefix: str
    bodies: list[str]
    external_start: int | None
    external_stop: int | None


def _can_write_weight(event: Event, weight: Fraction) -> bool:
    try:
        duration_affixes(weight, allow_whole=event.kind != "rest")
    except ValueError:
        return False
    return True


def _tuplet_emission_plan(
    events: list[Event],
    *,
    accidental_mode: AccidentalMode = "auto",
) -> _TupletEmission:
    actual_count = events[0].tuplet_count or len(events)
    normal_count = events[0].tuplet_normal_count or tuplet_normal_notes(actual_count)
    total = sum((event.duration for event in events), Fraction(0))
    equal_default = (
        len(events) == actual_count
        and normal_count == tuplet_normal_notes(actual_count)
        and all(event.duration == total / actual_count for event in events)
    )
    weights = [
        Fraction(1)
        if equal_default
        else event.duration * Fraction(actual_count, normal_count)
        for event in events
    ]
    length_prefix = next(
        (prefix for prefix, value in DURATION_PREFIXES.items() if value == total),
        "" if total == 1 else f"{total.numerator}/{total.denominator}",
    )
    if any(
        not _can_write_weight(event, weight)
        for event, weight in zip(events, weights, strict=True)
    ):
        denominator = lcm(*(weight.denominator for weight in weights))
        integers = [int(weight * denominator) for weight in weights]
        common = gcd(*integers)
        weights = [Fraction(weight // common) for weight in integers]
    external_start = 0 if events[0].slur_start else None
    external_stop = len(events) - 1 if events[-1].slur_stop else None
    bodies = [
        _event_to_tuplet_body(
            event,
            accidental_mode=accidental_mode,
            weight=weight,
            include_slur_start=index != external_start,
            include_slur_stop=index != external_stop,
        )
        for index, (event, weight) in enumerate(zip(events, weights, strict=True))
    ]
    return _TupletEmission(
        length_prefix=length_prefix,
        bodies=bodies,
        external_start=external_start,
        external_stop=external_stop,
    )


def _tuplet_to_token(
    events: list[Event],
    *,
    accidental_mode: AccidentalMode = "auto",
) -> str:
    plan = _tuplet_emission_plan(events, accidental_mode=accidental_mode)
    if all(re.fullmatch(r"[0-7][',]*", body) for body in plan.bodies):
        body = "".join(plan.bodies)
    else:
        body = " ".join(plan.bodies)
    prefix = "(" if plan.external_start is not None else ""
    suffix = ")" if plan.external_stop is not None else ""
    return f"{prefix}{plan.length_prefix}${body}${suffix}"


def _grace_mark_tokens(event: Event, accidental_mode: AccidentalMode) -> list[str]:
    tokens = []
    for position, pitches in (("q", event.grace_before), ("h", event.grace_after)):
        if pitches:
            grace_tokens = ",".join(
                pitch_to_token(pitch, accidental_mode=accidental_mode)
                for pitch in pitches
            )
            tokens.append(f"^{position}{{{grace_tokens}}}")
    return tokens


def _event_to_tuplet_body(
    event: Event,
    *,
    accidental_mode: AccidentalMode = "auto",
    weight: Fraction,
    include_slur_start: bool = True,
    include_slur_stop: bool = True,
) -> str:
    if event.kind == "rest":
        body = "0"
    else:
        tokens = [
            pitch_to_token(pitch, accidental_mode=accidental_mode)
            for pitch in event.pitches
        ]
        body = (
            "[" + "+".join(tokens) + "]"
            if len(tokens) > 1
            else tokens[0]
            if tokens
            else "0"
        )
    if weight != 1:
        duration_prefix, duration_suffix = duration_affixes(
            weight, allow_whole=event.kind != "rest"
        )
        body = duration_prefix + body + duration_suffix
    if event.tie_stop:
        body = "~" + body
    if event.slur_start and include_slur_start:
        body = "(" + body
    if event.slur_stop and include_slur_stop:
        body = body + ")"
    if event.tie_start:
        body = body + "~"
    prefixes: list[str] = []
    if event.dynamic:
        prefixes.append(f"\\{event.dynamic}")
    all_marks = list(
        event.articulations or ([event.articulation] if event.articulation else [])
    )
    for mark in event_mark_ids(
        all_marks,
        list(event.ornaments),
        list(event.technical),
    ):
        token = mark_token(mark)
        if token:
            prefixes.append(f"^{token}")
    if event.slide_stop:
        prefixes.append(f"^{_CONTINUOUS_SLIDE_TOKEN}")
    # Longest-match parsing would read a tremolo followed by a half weight
    # as the continuous slide ^lh. Keep standalone marks separate in that case.
    separator = ""
    if prefixes and prefixes[-1].startswith("^"):
        last = prefixes[-1][1:]
        combined = last + body
        if any(
            len(mark.token) > len(last) and combined.startswith(mark.token)
            for mark in PERFORMANCE_MARKS
        ):
            separator = " "
    body = separator.join([*prefixes, body])
    return " ".join([*_grace_mark_tokens(event, accidental_mode), body])
