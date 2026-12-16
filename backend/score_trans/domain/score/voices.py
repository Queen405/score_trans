"""声部内多声线（voice / lane）检测与分组。

MusicXML 解析会保留 ``Event.voice`` / ``Event.staff`` / ``Event.start``，
但 Audiveris 等 OMR 常把单旋律伪拆成多个 voice（时间上顺序拼接、互不
重叠）。本模块提供统一判据：**同一 staff、不同 voice、可见事件的时间
区间重叠** 才算真复调；``hidden``（删除休止符）与 ``generated``（补全
休止符）不参与判定。同一 voice 内的 chord 是单个多音 Event，天然不会
被误判为多声线。
"""

from __future__ import annotations

import re
from dataclasses import replace
from fractions import Fraction
from itertools import groupby

from ...models.score import Event, JianpuScore, Measure, TextBlock
from ..playback.playback_timeline import event_onsets, measure_boundaries
from ..notation.range_marks import OCTAVES
from .voice_padding import fill_voice_measure

# 声线键：(staff, voice)。voice 缺失时按 "1" 归一，与既有拍平逻辑一致。
LaneKey = tuple[str | None, str]

_STAFF_SUFFIX = re.compile(r"\s*\(\s*staff\s*(\d+)\s*\)\s*$", re.I)
_GRAND_STAFF_NAMES = frozenset(
    {
        "piano",
        "grand piano",
        "钢琴",
        "organ",
        "管风琴",
        "accordion",
        "手风琴",
        "harp",
        "竖琴",
        "扬琴",
    }
)


def split_staff_name(name: str) -> tuple[str, str | None]:
    """Separate the existing staff suffix from the part's displayed name."""
    match = _STAFF_SUFFIX.search(name)
    return (name[: match.start()].strip(), match[1]) if match else (name, None)


def is_grand_staff_name(name: str) -> bool:
    label, _ = split_staff_name(name)
    return " ".join(label.casefold().split()) in _GRAND_STAFF_NAMES


def lane_key(event: Event) -> LaneKey:
    voice = (event.voice or "1").strip()
    return (event.staff, voice or "1")


def _text_sort_key(value: str | None) -> tuple[int, int | str]:
    if value and value.isdigit():
        return (0, int(value))
    return (1, value or "")


def _lane_sort_key(key: LaneKey) -> tuple[tuple[int, int | str], tuple[int, int | str]]:
    staff, voice = key
    return (_text_sort_key(voice), _text_sort_key(staff))


def _is_lane_event(event: Event) -> bool:
    return event.kind in ("note", "rest") and not event.hidden and not event.generated


def _resolve_events(
    events: list[Event],
) -> list[tuple[int, Event, Fraction]]:
    """按文档顺序解析每个事件的起点；缺失 start 的事件沿用顺序游标。

    与 ``_normalize_measure`` 的游标语义一致：文本解析来源的事件（无 start）
    在文档顺序上天然首尾相接，跨 voice 不会因泳道分组而产生伪重叠。
    """
    resolved: list[tuple[int, Event, Fraction]] = []
    cursor = Fraction(0, 1)
    for index, event in enumerate(events):
        start = event.start if event.start is not None else cursor
        resolved.append((index, event, start))
        cursor = start + event.duration
    return resolved


def group_event_lanes(events: list[Event]) -> list[tuple[LaneKey, list[Event]]]:
    """按 (staff, voice) 分组可见事件，声线按 voice→staff 排序。"""
    groups: dict[LaneKey, list[tuple[Fraction, int, Event]]] = {}
    for index, event, start in _resolve_events(events):
        if not _is_lane_event(event):
            continue
        groups.setdefault(lane_key(event), []).append((start, index, event))
    lanes: list[tuple[LaneKey, list[Event]]] = []
    for key in sorted(groups, key=_lane_sort_key):
        ordered = [event for _start, _index, event in sorted(groups[key])]
        lanes.append((key, ordered))
    return lanes


def measure_lanes(measure: Measure) -> list[tuple[LaneKey, list[Event]]]:
    return group_event_lanes(measure.events)


def _lane_intervals(
    resolved: list[tuple[int, Event, Fraction]], key: LaneKey
) -> list[tuple[Fraction, Fraction]]:
    return [
        (start, start + event.duration)
        for _index, event, start in resolved
        if _is_lane_event(event) and lane_key(event) == key
    ]


def _intervals_overlap(
    a: list[tuple[Fraction, Fraction]], b: list[tuple[Fraction, Fraction]]
) -> bool:
    i = 0
    j = 0
    while i < len(a) and j < len(b):
        a_start, a_end = a[i]
        b_start, b_end = b[j]
        if a_start < b_end and b_start < a_end:
            return True
        if a_end <= b_end:
            i += 1
        else:
            j += 1
    return False


def events_are_polyphonic(events: list[Event]) -> bool:
    resolved = _resolve_events(events)
    keys = sorted(
        {
            lane_key(event)
            for _index, event, _start in resolved
            if _is_lane_event(event)
        },
        key=_lane_sort_key,
    )
    if len(keys) < 2:
        return False
    spans = [(key, _lane_intervals(resolved, key)) for key in keys]
    for i in range(len(spans)):
        for j in range(i + 1, len(spans)):
            (staff_a, voice_a), spans_a = spans[i]
            (staff_b, voice_b), spans_b = spans[j]
            if voice_a == voice_b or staff_a != staff_b:
                continue
            if _intervals_overlap(spans_a, spans_b):
                return True
    return False


def measure_is_polyphonic(measure: Measure) -> bool:
    return events_are_polyphonic(measure.events)


# MusicXML is already split by staff before export. Keep voice order within
# each staff, including declared voices that contain only visible rests.
PartKey = str | tuple[int, str]
StaffKey = tuple[PartKey, str]
VoicePlan = dict[StaffKey, tuple[str, ...]]


def _staff_key(score: JianpuScore) -> StaffKey:
    return (
        score.musicxml_part_id or (score.part_index, score.part_name),
        score.part_staff or "1",
    )


def collect_voice_plan(scores: list[JianpuScore]) -> VoicePlan:
    voices: dict[StaffKey, set[str]] = {}
    for score in scores:
        staff = voices.setdefault(_staff_key(score), set())
        staff.update(
            lane_key(event)[1]
            for measure in score.measures
            for event in measure.events
            if not event.generated
        )
    return {
        staff: tuple(sorted(identifiers, key=_text_sort_key))
        for staff, identifiers in voices.items()
    }


def preserve_voice_scores(
    scores: list[JianpuScore],
    *,
    voice_plan: VoicePlan | None = None,
    keep_measure_rests: bool = False,
) -> list[JianpuScore]:
    """Keep a stable row per voice and fill empty time to the shared bar end."""
    plan = collect_voice_plan(scores) if voice_plan is None else voice_plan
    return [
        row
        for _, page in groupby(scores, key=lambda score: score.page_index)
        for row in _preserve_voice_page(
            list(page), plan, keep_measure_rests=keep_measure_rests
        )
    ]


def _complete_musicxml_staves(
    scores: list[JianpuScore], plan: VoicePlan
) -> list[JianpuScore]:
    result: list[JianpuScore] = []
    for source_part, group in groupby(scores, key=lambda score: _staff_key(score)[0]):
        staves = list(group)
        if not isinstance(source_part, str):
            result.extend(staves)
            continue
        available = {_staff_key(score)[1]: score for score in staves}
        expected = available.keys() | {
            staff for part, staff in plan if part == source_part
        }
        for staff in sorted(expected, key=_text_sort_key):
            score = available.get(staff)
            if score is None:
                template = staves[0]
                score = replace(
                    template,
                    part_staff=staff,
                    text_blocks=[],
                    measures=[
                        replace(measure, beats=[], events=[], text_blocks=[])
                        for measure in template.measures
                    ],
                )
            result.append(score)
    return result


def _split_directions(measure: Measure, index: int, voice: str) -> list[TextBlock]:
    """音符声线拆为单独分谱后，范围记号改用新分谱的第一声线。"""
    blocks = []
    for block in measure.text_blocks:
        if block.direction_kind in {"wedge", "octave-shift"}:
            if block.direction_voice == voice or (
                block.direction_voice is None and index == 0
            ):
                blocks.append(replace(block, direction_lane=1, direction_voice="1"))
        elif index == 0:
            blocks.append(block)
    return blocks


def _preserve_voice_page(
    scores: list[JianpuScore], plan: VoicePlan, *, keep_measure_rests: bool
) -> list[JianpuScore]:
    cells = [
        [score.measures[i] if i < len(score.measures) else None for score in scores]
        for i in range(max(len(score.measures) for score in scores))
    ]
    edges = measure_boundaries(cells)
    spans = [end - start for start, end in zip(edges, edges[1:])]

    rows: list[JianpuScore] = []
    for score in _complete_musicxml_staves(scores, plan):
        voices = plan.get(_staff_key(score)) or ("1",)
        staff = score.part_staff or next(
            (e.staff for m in score.measures for e in m.events if e.staff), None
        )
        measures_by_voice = _voice_measures(
            score, spans, staff, voices, keep_measure_rests=keep_measure_rests
        )
        for index, measures in enumerate(measures_by_voice.values()):
            rows.append(
                replace(
                    score,
                    measures=measures,
                    title=score.title if not rows else None,
                    text_blocks=score.text_blocks if index == 0 else [],
                    part_index=len(rows),
                )
            )
    for row in rows:
        row.part_count = len(rows)
    return rows


def _voice_onsets(
    measure: Measure, voices: tuple[str, ...]
) -> dict[str, list[tuple[Fraction, Event]]]:
    groups: dict[str, list[tuple[Fraction, Event]]] = {voice: [] for voice in voices}
    for start, event in event_onsets(measure):
        if not event.generated:
            groups[lane_key(event)[1]].append((start, event))
    return groups


def _voice_measures(
    score: JianpuScore,
    spans: list[Fraction],
    staff: str | None,
    voices: tuple[str, ...],
    *,
    keep_measure_rests: bool,
) -> dict[str, list[Measure]]:
    measures_by_voice: dict[str, list[Measure]] = {voice: [] for voice in voices}
    for measure, span in zip(score.measures, spans):
        timed_by_voice = _voice_onsets(measure, voices)
        for index, (voice, timed) in enumerate(timed_by_voice.items()):
            row_measure = fill_voice_measure(
                measure,
                timed,
                span,
                (staff, voice),
                keep_measure_rests=keep_measure_rests,
            )
            _assign_voice_ranges(row_measure, measure, index, voice)
            measures_by_voice[voice].append(row_measure)
    return measures_by_voice


def _assign_voice_ranges(row: Measure, source: Measure, index: int, voice: str) -> None:
    """无声线标识的原谱标记只绘制一次，其余行直接写实际音高。"""
    row.text_blocks = _split_directions(source, index, voice)
    row.ranges = [
        replace(seg, lane=1, voice="1")
        for seg in source.ranges
        if (seg.voice == voice if seg.voice else index == 0)
    ]
    octaves = [seg for seg in row.ranges if seg.sign in OCTAVES]
    for event in row.events:
        if event.display_octaves and not any(
            seg.start <= (event.start or 0) < seg.end for seg in octaves
        ):
            event.display_octaves = 0
