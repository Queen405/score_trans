"""为渐强渐弱选择声线。先看完整曲谱，避免丢掉跨页的起止点。"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from dataclasses import replace
from fractions import Fraction
from itertools import chain

from ...models.score import JianpuScore, TextBlock
from ...utils.warnings import localized_warning
from ..part_alignment import TrackKey, score_page_keys
from ..range_marks import sign_for
from ..voices import measure_lanes, measure_is_polyphonic

logger = logging.getLogger(__name__)


def _edges(
    scores: list[JianpuScore],
) -> Iterator[tuple[TextBlock, Fraction, list[str]]]:
    offset = Fraction()
    for bar in chain.from_iterable(score.measures for score in scores):
        blocks = [
            b for b in bar.text_blocks if b.direction_kind == "wedge" and sign_for(b)
        ]
        if blocks:
            lanes = (
                [key[1] for key, _ in measure_lanes(bar)]
                if measure_is_polyphonic(bar)
                else []
            )
            for block in sorted(blocks, key=lambda b: b.start or 0):
                yield block, offset + (block.start or 0), lanes
        offset += bar.duration


def _matching_edges(scores: list[JianpuScore]) -> dict[int, int]:
    active: dict[tuple[str | None, str], tuple[Fraction, TextBlock, int]] = {}
    matched: dict[int, int] = {}
    for block, time, lanes in _edges(scores):
        key = (block.direction_voice, block.direction_attributes.get("number", "1"))
        if sign_for(block) != "!":
            lane = lanes.index(key[0]) + 1 if key[0] in lanes else 1
            active[key] = time, block, lane
            continue
        opening = active.pop(_opening_key(active, key), None)
        if opening and opening[0] < time:
            chosen = opening[2] if opening[2] <= max(1, len(lanes)) else 1
            matched[id(opening[1])] = matched[id(block)] = chosen
    return matched


def _opening_key(
    active: dict[tuple[str | None, str], tuple[Fraction, TextBlock, int]],
    key: tuple[str | None, str],
) -> tuple[str | None, str]:
    if key in active:
        return key
    candidates = [k for k in active if k[1] == key[1] and (not k[0] or not key[0])]
    return candidates[0] if len(candidates) == 1 else key


def _filtered(score: JianpuScore, matched: dict[int, int]) -> JianpuScore:
    measures = []
    for m in score.measures:
        blocks = [
            replace(b, direction_lane=matched[id(b)]) if id(b) in matched else b
            for b in m.text_blocks
            if b.direction_kind != "wedge" or not sign_for(b) or id(b) in matched
        ]
        if len(blocks) != len(m.text_blocks):
            localized_warning(
                logger,
                "warning.unmatchedWedge",
                "第 %s 小节渐强或渐弱缺少匹配端点，已省略该记号。",
                measure=m.source_number,
            )
        notes = list(m.transcription_notes)
        if score.musicxml_part_id:
            notes.extend(
                f"wedge {sign_for(b)} v{b.direction_lane} @{b.start or 0}"
                for b in m.text_blocks
                if b.direction_kind == "wedge" and sign_for(b) and id(b) not in matched
            )
        m = replace(m, text_blocks=blocks, transcription_notes=notes)
        measures.append(m)
    return replace(score, measures=measures)


def _has_wedge(score: JianpuScore) -> bool:
    return any(
        b.direction_kind == "wedge" for m in score.measures for b in m.text_blocks
    )


def writable_wedges(pages: list[list[JianpuScore]]) -> list[list[JianpuScore]]:
    if not any(_has_wedge(s) for page in pages for s in page):
        return pages
    tracks: dict[TrackKey, list[JianpuScore]] = {}
    for page, keys in zip(pages, score_page_keys(pages), strict=True):
        for score, key in zip(page, keys, strict=True):
            tracks.setdefault(key, []).append(score)
    matched = {}
    for track in tracks.values():
        matched.update(_matching_edges(track))
    return [[_filtered(s, matched) for s in page] for page in pages]
