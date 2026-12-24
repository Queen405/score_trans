"""为排版间距计算收集各和弦声线的图元约束。"""

from __future__ import annotations

from fractions import Fraction

from ....models.score import Event, Measure, TextBlock
from .chord_style import chord_spacing_box
from .geometry_types import VisualPart
from .spacing import SpacingItem, SpacingLane
from .style import PublicationStyle


def _is_lane_chord(block: TextBlock, lane_id: int) -> bool:
    return (
        block.role == "chord"
        and block.bbox is None
        and block.start is not None
        and (block.direction_lane or 1) == lane_id
    )


def _chord_lane_items(
    measures: list[Measure | None],
    lane_id: int,
    rank: int,
    style: PublicationStyle,
) -> list[SpacingItem]:
    items: list[SpacingItem] = []
    for measure in measures:
        if measure is None:
            continue
        for block in measure.text_blocks:
            if not _is_lane_chord(block, lane_id):
                continue
            box = chord_spacing_box(block.text, rank, style)
            items.append(
                SpacingItem(
                    Event("rest", Fraction(0), start=block.start),
                    (VisualPart("chord", box),),
                )
            )
    return items


def _chord_lanes(
    measures: list[Measure | None], style: PublicationStyle
) -> list[SpacingLane]:
    lane_ids = sorted(
        {
            block.direction_lane or 1
            for measure in measures
            if measure is not None
            for block in measure.text_blocks
            if block.role == "chord" and block.bbox is None and block.start is not None
        }
    )
    rank_of = {lane_id: rank for rank, lane_id in enumerate(lane_ids)}
    return [
        SpacingLane(
            tuple(_chord_lane_items(measures, lane_id, rank_of[lane_id], style)),
            rhythmic=False,
        )
        for lane_id in lane_ids
    ]
