"""上方和弦名标签的排版与场景节点构造。"""

from __future__ import annotations

from dataclasses import dataclass, replace
from fractions import Fraction

from ....models.score import Event, Measure, TextBlock
from .attributes import _measure_number_baseline
from .fonts import font_registry
from .geometry import measure_event_ink
from .layout_types import TextLayout, _PitchOverrides
from .pitch_offsets import _event_pitch_override
from .primitives import _text
from .scene import BBox, PublicationScene
from .style import PublicationStyle
from .tuplets import _tuplet_reserve
from .visual_events import _visual_events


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


def _above_event_top_rel(
    event: Event, style: PublicationStyle, pitch_overrides: _PitchOverrides | None
) -> float:
    top = (
        style.event_baseline
        + measure_event_ink(
            replace(event, lyric=None, lyrics={}),
            style,
            pitch_rows=_event_pitch_override(pitch_overrides, event),
        ).top
        - _tuplet_reserve(event, style)
    )
    if event.slur_start or event.slur_stop or event.tie_start or event.tie_stop:
        top -= max(style.slur_height, style.note_size * 1.4)
    if event.slide_start or event.slide_stop or event.trill_start or event.trill_stop:
        top -= style.slur_height
    return top


def _label_top_rel(style: PublicationStyle) -> float:
    registry = font_registry()
    tempo_top = (
        -9.0
        + registry.ink_bounds("♩", style.annotation_size, style.score_label_weight)[1]
    )
    num_top = (
        _measure_number_baseline(style)
        + registry.ink_bounds("1", style.measure_number_size, style.score_label_weight)[
            1
        ]
    )
    return min(tempo_top, num_top) - style.event_clearance


def _chord_cursor_top_rel(
    measure: Measure, layouts: list[TextLayout], context: ChordBandContext
) -> float:
    style, y = context.style, context.y
    range_tops = [item.bbox.y - y for item in layouts if item.role == "range"]
    event_tops = [
        _above_event_top_rel(event, style, context.pitch_overrides)
        for event in _visual_events(measure)
    ]
    content_top_rel = min(
        [style.event_baseline - style.note_size, *event_tops, *range_tops]
    )
    return min(content_top_rel - style.event_clearance, _label_top_rel(style))


def _chord_item_layout(
    block: TextBlock, baseline: float, context: ChordBandContext
) -> TextLayout:
    font_size = block.font_size or context.style.annotation_size
    registry = font_registry()
    ink_left, ink_top, ink_right, ink_bottom = registry.ink_bounds(
        block.text, font_size, 500
    )
    advance = registry.measure(block.text, font_size, 500)
    center_x = context.time_positions.get(block.start, context.x + context.width / 2)
    center_x = max(
        context.inner_left + advance / 2,
        min(context.inner_right - advance / 2, center_x),
    )
    bbox = BBox(
        center_x + ink_left - advance / 2,
        baseline + ink_top,
        ink_right - ink_left,
        ink_bottom - ink_top,
    )
    return TextLayout(
        block.text,
        bbox,
        "chord",
        block.direction_lane or 1,
        font_size,
        start=block.start,
    )


def _lane_chord_layouts(
    lane: int, chord_blocks: list[TextBlock], top_rel: float, context: ChordBandContext
) -> tuple[list[TextLayout], float]:
    lane_blocks = sorted(
        (b for b in chord_blocks if (b.direction_lane or 1) == lane),
        key=lambda b: b.start or Fraction(0),
    )
    items: list[TextLayout] = []
    baseline = context.y + top_rel
    for index, block in enumerate(lane_blocks):
        size = block.font_size or context.style.annotation_size
        if index == 0:
            ink_bottom = font_registry().ink_bounds(block.text, size, 500)[3]
            baseline = context.y + top_rel - ink_bottom
        item = _chord_item_layout(block, baseline, context)
        items.append(item)
    next_top = min(item.bbox.y for item in items) - context.y
    return items, next_top - context.style.event_clearance


def measure_chord_layouts(
    measure: Measure, context: ChordBandContext, layouts: list[TextLayout]
) -> list[TextLayout]:
    chord_blocks = measure_chord_blocks(measure)
    if not chord_blocks:
        return []
    cursor_top_rel = _chord_cursor_top_rel(measure, layouts, context)
    result: list[TextLayout] = []
    lanes = sorted({block.direction_lane or 1 for block in chord_blocks})
    for lane in lanes:
        items, cursor_top_rel = _lane_chord_layouts(
            lane, chord_blocks, cursor_top_rel, context
        )
        result.extend(items)
    return result


def draw_chord_text(
    scene: PublicationScene,
    layout: TextLayout,
    x: float,
    width: float,
    style: PublicationStyle,
) -> None:
    ink_left, ink_top, _, _ = font_registry().ink_bounds(
        layout.text, layout.font_size, 500
    )
    advance = font_registry().measure(layout.text, layout.font_size, 500)
    node = _text(
        "chord-symbol",
        layout.bbox.x + advance / 2 - ink_left,
        layout.bbox.y - ink_top,
        layout.text,
        layout.font_size,
        anchor="middle",
    )
    node.attrs["data-bbox"] = layout.bbox.as_data()
    node.attrs["data-content-start"] = x + style.barline_gutter
    node.attrs["data-content-end"] = x + width - style.barline_gutter
    scene.add(node)
