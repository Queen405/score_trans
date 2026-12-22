"""上方和弦名标签的排版（共用 chord_style 度量与绘制）。"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

from ....models.score import Measure, TextBlock
from .chord_style import (
    chord_base_size,
    chord_lane1_baseline_rel,
    chord_lane_step,
    chord_measure_bbox,
    draw_chord_label,
    layout_chord_text,
)
from .layout_types import TextLayout, _PitchOverrides
from .scene import PublicationScene
from .style import PublicationStyle


@dataclass(slots=True)
class ChordBandContext:
    x: float
    width: float
    y: float
    style: PublicationStyle
    time_positions: dict[Fraction, float]
    pitch_overrides: _PitchOverrides | None = None

    @property
    def inner_left(self) -> float:
        return self.x + self.style.barline_gutter

    @property
    def inner_right(self) -> float:
        return self.x + self.width - self.style.barline_gutter


def measure_chord_blocks(measure: Measure) -> list[TextBlock]:
    return [
        block
        for block in measure.text_blocks
        if block.role == "chord" and block.bbox is None and block.text.strip()
    ]


def _lane_blocks(chord_blocks: list[TextBlock], lane: int) -> list[TextBlock]:
    return sorted(
        (b for b in chord_blocks if (b.direction_lane or 1) == lane),
        key=lambda b: b.start or Fraction(0),
    )


def _chord_layout_for_block(
    block: TextBlock, baseline_y: float, context: ChordBandContext
) -> TextLayout:
    geometry = layout_chord_text(block.text, context.style)
    center_x = context.time_positions.get(block.start, context.x + context.width / 2)
    center_x = max(
        context.inner_left + geometry.advance / 2,
        min(context.inner_right - geometry.advance / 2, center_x),
    )
    bbox = chord_measure_bbox(geometry, center_x, baseline_y)
    lane = block.direction_lane or 1
    return TextLayout(
        block.text,
        bbox,
        "chord",
        lane,
        chord_base_size(context.style),
        start=block.start,
    )


def measure_chord_layouts(
    measure: Measure, context: ChordBandContext
) -> list[TextLayout]:
    chord_blocks = measure_chord_blocks(measure)
    if not chord_blocks:
        return []
    lanes = sorted({block.direction_lane or 1 for block in chord_blocks})
    lane1_baseline = context.y + chord_lane1_baseline_rel(context.style)
    step = chord_lane_step(context.style)
    result: list[TextLayout] = []
    for rank, lane in enumerate(lanes):
        baseline_y = lane1_baseline - rank * step
        for block in _lane_blocks(chord_blocks, lane):
            result.append(_chord_layout_for_block(block, baseline_y, context))
    return result


def draw_chord_text(
    scene: PublicationScene,
    layout: TextLayout,
    x: float,
    width: float,
    style: PublicationStyle,
) -> None:
    draw_chord_label(
        scene,
        layout.text,
        layout.bbox,
        style,
        x + style.barline_gutter,
        x + width - style.barline_gutter,
    )


__all__ = [
    "ChordBandContext",
    "measure_chord_blocks",
    "measure_chord_layouts",
    "draw_chord_text",
]
