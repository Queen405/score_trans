"""只写出可配对的渐强渐弱。先看完整曲谱，避免丢掉跨页的起止点。"""

from __future__ import annotations

import logging
from dataclasses import replace
from fractions import Fraction
from itertools import chain

from ...models.score import JianpuScore, TextBlock
from ...utils.warnings import localized_warning
from ..part_alignment import TrackKey, score_page_keys
from ..range_marks import sign_for

logger = logging.getLogger(__name__)


def _matching_edges(scores: list[JianpuScore]) -> set[int]:
    active: dict[tuple[int, str], tuple[Fraction, TextBlock]] = {}
    matched: set[int] = set()
    offset = Fraction()
    for bar in chain.from_iterable(score.measures for score in scores):
        for block in sorted(bar.text_blocks, key=lambda b: b.start or 0):
            if block.direction_kind != "wedge" or not sign_for(block):
                continue
            key = (
                block.direction_lane,
                block.direction_attributes.get("number", "1"),
            )
            time = offset + (block.start or 0)
            if sign_for(block) != "!":
                active[key] = time, block
            elif (opening := active.pop(key, None)) and opening[0] < time:
                matched.update((id(opening[1]), id(block)))
        offset += bar.duration
    return matched


def _filtered(score: JianpuScore, matched: set[int]) -> JianpuScore:
    measures = []
    for m in score.measures:
        blocks = [
            b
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
            m = replace(m, text_blocks=blocks)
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
    matched = set().union(*(_matching_edges(track) for track in tracks.values()))
    return [[_filtered(s, matched) for s in page] for page in pages]
