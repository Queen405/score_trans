"""只把完整可写的音符和连音组放入八度线，边缘音符按实际音高写出。"""

from __future__ import annotations

import logging
from collections import defaultdict
from fractions import Fraction
from itertools import groupby

from ....models.common.types import PolyphonyMode
from ....models.score import Event, JianpuScore, Measure, TextBlock
from ....utils.warnings import localized_warning
from ...score.part_alignment import TrackKey, score_page_keys
from ...notation.range_marks import OCTAVES, sign_for
from .emission_lanes import _measure_event_groups
from .event_tokens import _collect_tuplet_events, _is_complete_tuplet

logger = logging.getLogger(__name__)


def _voice_lane(block: TextBlock, lanes: list[list[Event]]) -> int | None:
    """MusicXML 的 voice 编号未必连续，写出时按实际 & 的顺序定位。"""
    if not block.direction_voice:
        return 1
    for i, events in enumerate(lanes, 1):
        if any((e.voice or "1") == block.direction_voice for e in events if e.pitches):
            return i
    if 1 <= block.direction_lane <= len(lanes):
        return block.direction_lane
    return None


def _snap_edge(block: TextBlock, events: list[Event], measure: Measure) -> None:
    """只在完整音符或连音组的边界放置八度线。"""
    position = block.start or Fraction()
    cursor = Fraction()
    i = 0
    while i < len(events):
        event = events[i]
        group = [event]
        if event.tuplet_start and event.tuplet_count:
            tuplet = _collect_tuplet_events(events, i)
            if _is_complete_tuplet(tuplet):
                group = tuplet
        end = cursor + sum(e.duration for e in group)
        if cursor < position < end:
            block.start = end if sign_for(block) == "8!" else cursor
            if len(group) > 1:
                localized_warning(
                    logger,
                    "warning.tupletOctave",
                    "第 %s 小节八度线扩至连音组边界，已补偿组内音高。",
                    measure=measure.source_number,
                )
            return
        cursor = end
        i += len(group)
    block.start = min(position, cursor)


def _apply_written_octaves(
    events: list[Event], blocks: list[TextBlock], shift: int
) -> int:
    """只抵消这条输出声线实际写出的八度变化，无法标注时保留真实音高。"""
    cursor = Fraction()
    index = 0
    for event in events:
        while index < len(blocks) and (blocks[index].start or 0) <= cursor:
            shift = OCTAVES[sign_for(blocks[index])]
            index += 1
        event.display_octaves = shift
        cursor += event.duration
    return OCTAVES[sign_for(blocks[-1])] if blocks else shift


def _octave_blocks(measure: Measure) -> list[TextBlock]:
    return sorted(
        (
            b
            for b in measure.text_blocks
            if b.direction_kind == "octave-shift" and sign_for(b)
        ),
        key=lambda b: b.start or 0,
    )


def _place_edges(
    measure: Measure,
    lanes: list[list[Event]],
    offset: Fraction,
    active: dict[tuple[int, str], tuple[Fraction, TextBlock]],
    remove: set[int],
) -> None:
    for block in _octave_blocks(measure):
        key = block.direction_lane, block.direction_attributes.get("number", "1")
        lane = _voice_lane(block, lanes)
        if lane is None or measure.multi_rest_count > 1:
            remove.add(id(block))
        else:
            block.direction_lane = lane
            _snap_edge(block, lanes[lane - 1], measure)
        _pair_edge(block, key, offset + (block.start or 0), active, remove)


def _pair_edge(
    block: TextBlock,
    key: tuple[int, str],
    position: Fraction,
    active: dict[tuple[int, str], tuple[Fraction, TextBlock]],
    remove: set[int],
) -> None:
    if sign_for(block) != "8!":
        if key in active:
            remove.add(id(active[key][1]))
        # 同一输出声线只可开启一条八度线。嵌套线必须成对省略。
        if any(
            b.direction_lane == block.direction_lane and id(b) not in remove
            for _, b in active.values()
        ):
            remove.add(id(block))
        active[key] = position, block
        return
    opening = active.pop(key, None)
    if opening is None:
        remove.add(id(block))
        return
    start, first = opening
    if (
        start >= position
        or first.direction_lane != block.direction_lane
        or not remove.isdisjoint((id(first), id(block)))
    ):
        remove.update((id(first), id(block)))


def _prepare_track(measures: list[Measure], mode: PolyphonyMode) -> None:
    active: dict[tuple[int, str], tuple[Fraction, TextBlock]] = {}
    remove: set[int] = set()
    offset = Fraction()
    rows = []
    for i, m in enumerate(measures):
        lanes = _measure_event_groups(measures, i, mode, has_leading_declaration=False)
        rows.append(lanes)
        _place_edges(m, lanes, offset, active, remove)
        offset += m.duration
    # 孤立端点不能写成可解析的范围，直接用实际音高，不补造终点。
    remove.update(id(block) for _, block in active.values())
    shifts: dict[int, int] = {}
    for measure, lanes in zip(measures, rows, strict=True):
        if any(id(b) in remove for b in measure.text_blocks):
            localized_warning(
                logger,
                "warning.missingOctaveEnd",
                "第 %s 小节八度线缺少可配对的端点，已按实际音高标注。",
                measure=measure.source_number,
            )
        measure.text_blocks = [b for b in measure.text_blocks if id(b) not in remove]
        blocks = _octave_blocks(measure)
        for lane, events in enumerate(lanes, 1):
            marks = [b for b in blocks if b.direction_lane == lane]
            shifts[lane] = _apply_written_octaves(events, marks, shifts.get(lane, 0))


def prepare_octave_ranges(scores: list[JianpuScore], mode: PolyphonyMode) -> None:
    """以跨页声部为单位，仅按实际写出的八度线抵消音高，始终操作写出副本。"""
    if not any(
        _octave_blocks(m) or any(e.display_octaves for e in m.events)
        for score in scores
        for m in score.measures
    ):
        return
    pages = [list(group) for _, group in groupby(scores, key=lambda s: s.page_index)]
    tracks: dict[TrackKey, list[Measure]] = defaultdict(list)
    for row, keys in zip(pages, score_page_keys(pages), strict=True):
        for score, key in zip(row, keys, strict=True):
            tracks[key].extend(score.measures)
    for measures in tracks.values():
        _prepare_track(measures, mode)
